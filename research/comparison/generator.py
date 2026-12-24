"""One line per generated index, with shrinking and persistence disabled."""

import ast
import contextlib
import json
import sys
from random import Random


def propose(index):
    print(index, flush=True)
    return json.loads(input())


def hypothesis_trial(config):
    stopped = False

    def done(index):
        nonlocal stopped
        if not stopped:
            stopped = not propose(index)
        return stopped

    with contextlib.suppress(NoSuchExample):
        find(
            st.integers(min_value=0, max_value=len(config["rows"]) - 1),
            done,
            settings=settings(
                database=None, deadline=None, phases=[Phase.generate], max_examples=4096
            ),
            random=Random(config["seed"]),
        )


def ranked(config):
    rows = config["rows"]
    effects = [set() for _ in rows]
    if config["function"] == "score":
        # Minimized Java reproducer contains only return x + y.
        expr = ast.parse("x + y", mode="eval").body
        effects = [
            _observe(expr, dict(zip(("x", "y"), row, strict=True)), "java", config["target"])
            for row in rows
        ]
    return rank(rows, effects, 4)


if __name__ == "__main__":
    method = sys.argv[1]
    if method == "hypothesis":
        from hypothesis import Phase, find, settings
        from hypothesis import strategies as st
        from hypothesis.errors import NoSuchExample
    elif method == "codeweaver":
        from codeweaver.adaptive import rank
        from codeweaver.counterexamples import _observe

    for line in sys.stdin:
        cfg = json.loads(line)
        if method == "hypothesis":
            hypothesis_trial(cfg)
        else:
            prefix = ranked(cfg) if method == "codeweaver" else []
            for i in prefix + [i for i in range(len(cfg["rows"])) if i not in prefix]:
                if not propose(i):
                    break
        print("null", flush=True)
