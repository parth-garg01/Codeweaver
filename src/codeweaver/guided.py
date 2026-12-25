"""Bounded integer path exploration. No source compilation, imports or eval."""

from __future__ import annotations

import ast
import operator
from itertools import islice

from codeweaver import adaptive
from codeweaver.errors import CodeWeaverError

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
TESTS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
MIN, MAX = -(2**31), 2**31 - 1


class Undefined(Exception):
    """A candidate leaves the bounded arithmetic or control-flow subset."""


class Program:
    def __init__(self, text: str, name: str, target: str):
        functions = [
            n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name
        ]
        if len(functions) != 1:
            raise CodeWeaverError("guided probes need one named integer function")
        fn = functions[0]
        args = fn.args
        self.names = [a.arg for a in args.args]
        self.target = target
        self.body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
        if (
            not 1 <= len(self.names) <= 12
            or args.defaults
            or args.posonlyargs
            or args.kwonlyargs
            or args.vararg
            or args.kwarg
            or fn.decorator_list
            or "range" in self.names
            or not all(
                isinstance(t, ast.Name) and t.id == "int"
                for t in [fn.returns, *(a.annotation for a in args.args)]
            )
        ):
            raise CodeWeaverError(
                "guided probes require 1–12 typed int arguments and an int return"
            )
        self.sites: dict[ast.AST, int] = {}
        nodes = [n for stmt in self.body for n in ast.walk(stmt)]
        if len(nodes) > 512:
            raise CodeWeaverError("guided function exceeds 512 syntax nodes")
        loops = {stmt.iter for stmt in nodes if isinstance(stmt, ast.For)}
        for n in nodes:
            if isinstance(n, ast.For | ast.While) and n.orelse:
                raise CodeWeaverError("loop else is unsupported")
            if isinstance(n, ast.AnnAssign) and (
                n.value is None
                or not isinstance(n.annotation, ast.Name)
                or n.annotation.id != "int"
            ):
                raise CodeWeaverError("guided local annotations require initialized int values")
            if isinstance(n, ast.Assign | ast.AnnAssign | ast.AugAssign | ast.For):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if (
                    len(targets) != 1
                    or not isinstance(targets[0], ast.Name)
                    or targets[0].id == "range"
                ):
                    raise CodeWeaverError("guided assignments need a single local variable")
            if isinstance(n, ast.Constant) and (
                type(n.value) is not int or not MIN <= n.value <= MAX
            ):
                raise CodeWeaverError("guided constants must be signed int32")
            if isinstance(n, ast.Compare):
                if len(n.ops) != 1:
                    raise CodeWeaverError("split chained comparisons into separate conditions")
            if isinstance(n, ast.BinOp | ast.AugAssign | ast.Compare):
                self.sites[n] = len(self.sites)
            if isinstance(n, ast.Call) and (
                n not in loops
                or not isinstance(n.func, ast.Name)
                or n.func.id != "range"
                or n.keywords
                or not 1 <= len(n.args) <= 3
            ):
                raise CodeWeaverError("only for loops over range are supported")
            if not isinstance(
                n,
                (
                    ast.Assign,
                    ast.AnnAssign,
                    ast.AugAssign,
                    ast.Return,
                    ast.If,
                    ast.IfExp,
                    ast.For,
                    ast.While,
                    ast.Call,
                    ast.Name,
                    ast.Constant,
                    ast.Load,
                    ast.Store,
                    ast.UnaryOp,
                    ast.USub,
                    ast.BinOp,
                    ast.Compare,
                    ast.BoolOp,
                    ast.And,
                    ast.Or,
                    *OPS,
                    *TESTS,
                ),
            ):
                raise CodeWeaverError(f"unsupported guided syntax: {type(n).__name__}")
        if len(self.sites) > 64:
            raise CodeWeaverError("guided probes support at most 64 sites")

    def trace(self, row, fault=None, *, taken=None):
        if len(row) != len(self.names):
            raise CodeWeaverError("case arity does not match function")
        env = dict(zip(self.names, row, strict=True))
        remaining = 2048
        local = set()
        paths = set()
        margins = {}

        def checked(v):
            if not -(2**63) <= v < 2**63:
                raise Undefined
            return v

        def binary(n, a, b):
            op = OPS[type(n.op)]
            value = op(a, b)
            if self.target == "typescript" and abs(value) >= 2**53:
                rounded = int(float(value))
                if rounded != value:
                    key = f"{self.sites[n]}:binary64"
                    local.add(key)
                    if key == fault:
                        return checked(rounded)
            for alt in OPS.values():
                key = f"{self.sites[n]}:use-{alt.__name__}"
                if alt is not op and alt(a, b) != value:
                    local.add(key)
                    if key == fault:
                        return checked(alt(a, b))
            return checked(value)

        def expr(n):
            nonlocal remaining
            remaining -= 1
            if remaining < 0:
                raise Undefined
            if isinstance(n, ast.Name):
                if n.id not in env:
                    raise Undefined
                return env[n.id]
            if isinstance(n, ast.Constant):
                return n.value
            if isinstance(n, ast.UnaryOp):
                return checked(-expr(n.operand))
            if isinstance(n, ast.BinOp):
                return binary(n, expr(n.left), expr(n.right))
            if isinstance(n, ast.Compare):
                a, b = expr(n.left), expr(n.comparators[0])
                i = self.sites[n]
                margins.setdefault(i, a - b)
                key = f"{i}:invert"
                local.add(key)
                result = TESTS[type(n.ops[0])](a, b) != (key == fault)
                paths.add(f"branch:{i}:{int(result)}")
                if abs(a - b) <= 1:
                    paths.add(f"boundary:{i}:{a - b}")
                return result
            if isinstance(n, ast.BoolOp):
                for part in n.values:
                    result = expr(part)
                    if bool(result) == isinstance(n.op, ast.Or):
                        break
                return result
            if isinstance(n, ast.IfExp):
                decision = expr(n.test)
                if decision and taken is not None:
                    taken.add((n.lineno, n.col_offset))
                return expr(n.body if decision else n.orelse)
            raise Undefined

        def block(stmts):
            for n in stmts:
                if isinstance(n, ast.Return):
                    return expr(n.value)
                if isinstance(n, ast.Assign):
                    env[n.targets[0].id] = expr(n.value)
                elif isinstance(n, ast.AnnAssign):
                    env[n.target.id] = expr(n.value)
                elif isinstance(n, ast.AugAssign):
                    env[n.target.id] = binary(n, expr(n.target), expr(n.value))
                elif isinstance(n, ast.If):
                    decision = expr(n.test)
                    if decision and taken is not None:
                        taken.add((n.lineno, n.col_offset))
                    value = block(n.body if decision else n.orelse)
                    if value is not None:
                        return value
                elif isinstance(n, ast.For | ast.While):
                    if isinstance(n, ast.For):
                        params = [expr(v) for v in n.iter.args]
                        if len(params) == 3 and not params[2]:
                            raise Undefined
                        values = range(*params)
                        if values[64:]:
                            raise Undefined
                        iterator = iter(values)
                    for turn in range(65):
                        if isinstance(n, ast.For):
                            i = next(iterator, None)
                            if i is None:
                                break
                            env[n.target.id] = i
                        elif not expr(n.test):
                            break
                        if turn == 64:
                            raise Undefined
                        value = block(n.body)
                        if value is not None:
                            return value
                else:
                    raise Undefined
            return None

        result = block(self.body)
        if type(result) is not int or (self.target == "typescript" and abs(result) >= 2**53):
            raise Undefined
        return result, local, paths, margins

    def effects(self, row):
        result, local, paths, _ = self.trace(row)
        effects = set()
        for fault in local:
            try:
                changed = self.trace(row, fault)[0]
            except Undefined:
                continue
            if result != changed:
                effects.add(fault)
        return local, effects, paths

    def candidates(self):
        """Solve observed affine margins along one coordinate, then recheck each path."""
        n = len(self.names)
        anchors = [(fill,) * n for fill in (0, 1, -1)]
        pool = dict.fromkeys(anchors)
        for i in range(n):
            for v in (2, -2, 46340, -46341, 94906267, MIN, MAX):
                pool[tuple(v if j == i else 0 for j in range(n))] = None
        for _ in range(3):
            generated = {}
            for row in anchors[:64]:
                try:
                    margins = self.trace(row)[3]
                except Undefined:
                    continue
                if not margins:
                    continue
                for i, x in enumerate(row):
                    step = 1 if x < MAX else -1
                    other = (*row[:i], x + step, *row[i + 1 :])
                    try:
                        neighbor = self.trace(other)[3]
                    except Undefined:
                        continue
                    for site, delta in margins.items():
                        slope = (neighbor.get(site, delta) - delta) * step
                        if not slope:
                            continue
                        root = x - delta // slope
                        for v in (root, root - 1, root + 1):
                            key = (*row[:i], v, *row[i + 1 :])
                            if MIN <= v <= MAX and key not in pool:
                                generated[key] = None
                    if len(generated) + len(pool) >= 512:
                        break
                if len(generated) + len(pool) >= 512:
                    break
            anchors = list(islice(generated, 512 - len(pool)))
            pool.update(dict.fromkeys(anchors))
            if not anchors or len(pool) >= 512:
                break
        # Include a small interior grid even for straight-line and unary functions.
        for v in range(2, 66):
            if len(pool) >= 512:
                break
            pool[(v,) * n] = None
        return [list(r) for r in pool]


def guards_first(program, seeds, budget, observe=None, predict=None, *, candidates=None):
    """Greedily cover complete true arms. Partial short-circuit matches earn no credit."""

    def trace(row):
        taken = set()
        program.trace(row, taken=taken)
        return {f"guard:{line:08d}:{col:05d}" for line, col in taken}

    covered = set()
    for row in seeds:
        try:
            covered.update(trace(row))
        except Undefined as exc:
            raise CodeWeaverError("seed outside bounded guided domain") from exc
    pool = program.candidates() if candidates is None else candidates
    choices = []
    excluded = 0
    seen = {tuple(row) for row in seeds}
    for row in pool:
        if tuple(row) in seen:
            continue
        seen.add(tuple(row))
        try:
            labels = trace(row) - covered
        except Undefined:
            excluded += 1
            continue
        choices.append((row, labels))
    if not choices and not seeds:
        raise CodeWeaverError("no bounded guided candidates")
    # Source order gives deterministic tie breaking across independent arms.
    choices.sort(key=lambda pair: min(pair[1], default="~"))
    rows = [r for r, _ in choices]
    effects = [e for _, e in choices]
    chosen, report = adaptive._plan(
        rows, effects, min(budget, 256 - len(seeds)), seeds, predict, observe
    )
    reached = covered.union(*(effects[i] for i in chosen))
    return {
        "strategy": "guardsFirst",
        "added": [rows[i] for i in chosen],
        "adaptive": report,
        "distinguished": sorted(reached),
        "uncovered": sorted(set().union(*effects) - reached),
        "excludedOutOfDomain": excluded,
    }


def explore(program, seeds, budget, observe=None, predict=None):
    covered = set()
    for seed in seeds:
        try:
            _, effects, paths = program.effects(seed)
        except Undefined as exc:
            raise CodeWeaverError("seed outside bounded guided domain") from exc
        covered.update(effects | paths)
    rows = []
    labels = []
    excluded = 0
    for row in program.candidates():
        if row in seeds:
            continue
        try:
            _, effects, paths = program.effects(row)
        except Undefined:
            excluded += 1
            continue
        rows.append(row)
        labels.append((effects | paths) - covered)
    if not rows and not seeds:
        raise CodeWeaverError("no bounded guided candidates")
    chosen, report = adaptive._plan(
        rows, labels, min(budget, 256 - len(seeds)), seeds, predict, observe
    )
    reached = set().union(*(labels[i] for i in chosen))
    return {
        "added": [rows[i] for i in chosen],
        "adaptive": report,
        "distinguished": sorted(covered | reached),
        "uncovered": sorted(set().union(*labels) - reached),
        "excludedOutOfDomain": excluded,
    }


def shrink(row, fails, budget):
    """Coordinate descent. Only accept a strictly smaller re-executed mismatch."""
    best = row.copy()
    tried = {tuple(row)}
    calls = 0
    while calls < budget:
        start = best.copy()
        for i, x in enumerate(start):
            if not x:
                continue
            sign = 1 if x > 0 else -1
            low, high = -1, abs(x)
            while high - low > 1 and calls < budget:
                mid = 0 if low < 0 else (low + high) // 2
                candidate = best.copy()
                candidate[i] = sign * mid
                if tuple(candidate) not in tried:
                    tried.add(tuple(candidate))
                    calls += 1
                    if fails(candidate):
                        best = candidate
                        high = mid
                        continue
                low = mid
        if start == best:
            break
    return {"original": row, "reduced": best, "attempts": calls, "budget": budget}
