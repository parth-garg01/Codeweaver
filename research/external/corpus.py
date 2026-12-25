"""Recover the pinned AVATAR-TC pairs, without executing them."""

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import urlopen

MANIFEST = json.loads(Path(__file__).with_name("manifest.json").read_bytes())
PANELS = {
    "sequence": (23, 352, 666, 1052, 1540),
    "digits": (47, 785, 850, 1061, 1016),
    "condition": (65, 205, 510, 568, 598),
    "quotient": (132, 138, 172, 786, 1564),
}
GROUP = {line: family for family, lines in PANELS.items() for line in lines}


def archive(root, fetch):
    for name, digest in MANIFEST["files"].items():
        path = root / name
        if fetch and not path.exists():
            folder = "SoTA-results" if name.endswith(".results") else "AVATAR-TC"
            if name.startswith("CoTranBaseline"):
                folder = "proposed-results"
            base = "https://raw.githubusercontent.com/PrithwishJana/CoTran/"
            with urlopen(f"{base}{MANIFEST['revision']}/{folder}/{name}", timeout=60) as response:
                raw = response.read(40_000_000)
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"unreviewed download {name}")
            with path.open("xb") as stream:
                stream.write(raw)
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"unexpected contents of {name}")
        yield name, raw.decode().replace("\r\n", "\n")


def same(a, b):
    left, right = a.casefold().split(), b.casefold().split()
    if len(left) != len(right):
        return False
    for x, y in zip(left, right, strict=True):
        if x == y:
            continue
        try:
            if Decimal(x) != Decimal(y):
                return False
        except InvalidOperation:
            return False
    return True


def restore(text, language):
    # Only the quoted literals in this pinned subset. ▁ encodes a space.
    text = re.sub(r""""[^"]*"|'[^']*[']""", lambda m: m[0].replace(" ", "").replace("▁", " "), text)
    if language == "java":
        return text
    depth = 0
    lines = []
    for part in text.split("NEW_LINE"):
        part = part.strip()
        while part.partition(" ")[0] in ("INDENT", "DEDENT"):
            depth += 1 if part.startswith("INDENT") else -1
            part = part[7:].lstrip()
        if depth < 0:
            raise ValueError("unbalanced indentation")
        if part:
            lines.append("    " * depth + part)
    if depth != 0:
        raise ValueError("unclosed indentation")
    return "\n".join(lines) + "\n"


def recover(root, fetch=False):
    items = MANIFEST["items"]
    if len(items) != 50 or len({x["task"] for x in items}) != 50:
        raise ValueError("expected 50 distinct problems")
    sources, logs = {}, {}
    for name, text in archive(root, fetch):
        if not name.endswith(".results"):
            sources[name.split(".")[-1]] = text.splitlines()
            continue
        wanted = {x["line"] for x in items if x["log"] == name}
        for entry in text.split("---> lineNum: ")[1:]:
            line = int(entry.split("\n", 1)[0])
            if line not in wanted or "DIDN'T MATCH" not in entry:
                continue
            header, body = entry.split("---> outputs:\n", 1)
            raw, console = body.split("---> console_out:\n", 1)
            expected, translation = raw.split("\n\n", 1)
            if (name, line) in logs:
                raise ValueError("ambiguous log entry")
            logs[name, line] = {
                "task": header.splitlines()[1].split()[-1],
                "input": header.split("---> inputs:\n")[1].strip(),
                "expected": expected.strip(),
                "wrong": console.split("DIDN'T MATCH")[0].strip(),
                "translation": translation.strip(),
            }
    for item in items:
        name, line = item["log"], item["line"]
        record = logs[name, line]
        if record["task"] != item["task"] or sources["id"][line - 1].strip() != item["task"]:
            raise ValueError("problem ID mismatch")
        if not record["wrong"] or same(record["expected"], record["wrong"]):
            raise ValueError("missing wrong answer")
        source = name.split("-")[1]
        yield {
            **item,
            **record,
            "source": source,
            "original": restore(sources[source][line - 1], source),
        }
