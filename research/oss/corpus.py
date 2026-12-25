"""Reviewed open-source functions, isolated without modifying executable statements."""

import hashlib
import json
from itertools import product
from pathlib import Path
from urllib.request import urlopen

FILES = json.loads(Path(__file__).with_name("files.json").read_bytes())
LANGUAGES = ("c", "cpp", "java", "typescript", "python")


def fetch(item, checkout=None):
    url = "https://raw.githubusercontent.com/{repo}/{revision}/{file}".format(**item)
    if checkout is not None:
        data = (checkout / item["repo"].split("/")[-1] / item["file"]).read_bytes()
    else:
        with urlopen(url, timeout=30) as response:
            data = response.read(1024 * 1024)
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise ValueError(f"unreviewed file {url}")
    return data


def isolate(content, language, lines):
    name, start, end = lines
    snippet = "\n".join(content.decode().splitlines()[start - 1 : end]) + "\n"
    if name + "(" not in snippet:
        raise ValueError("invalid line range")
    if language == "java":
        return "class Subject {\n" + snippet + "}\n"
    if language == "typescript":
        return "// codeweaver: binary64\nexport " + snippet
    return snippet


def inputs(name):
    probabilities = (0.0, 0.1, 0.5, 0.9, 1.0)
    if name == "func":
        return [[x / 10] for x in range(-40, 41)]
    if name == "getPointKey":
        return [
            [i, j, rows, cols]
            for rows, cols in ((1, 1), (3, 5), (7, 4))
            for i, j in product(range(rows), range(cols))
        ]
    if name.startswith("addition_rule_"):
        return [
            list(t)
            for t in product(probabilities, repeat=2 if name.endswith("_independent") else 3)
        ]
    if name == "twoProductLow":
        parts = ((1.0, 0.0), (-2.0, 2**-30), (4.0, -(2**-31)), (0.25, 2**-28), (1024.0, 2**-20))
        return [[a, b, c, d, (a + b) * (c + d)] for (a, b), (c, d) in product(parts, repeat=2)]
    if name in ("representableDelta", "midpoint"):
        return [
            list(t)
            for t in product((-1e12, -1.0, -0.0, 0.0, 5e-324, 2**-53, 0.1, 1.0, 1e12), repeat=2)
        ]
    if name == "triArea":
        points = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (-1.5, 2.25), (0.1, 0.2))
        return [list(a + b + c) for a, b, c in product(points, repeat=3)]
    if name == "determinant":
        return [list(t) for t in product((-1.0, 0.0, 0.1, 1.0), repeat=4)]
    if name == "_posixify":
        return [
            [s] for s in ("", "one", "Some Name", " A  B ", "a\tb", "Ω\nX", "mañana", "A\u00a0B")
        ]
    if name == "_is_entity_header":
        bases = (
            "content-type",
            "content-encoding",
            "content-language",
            "content-length",
            "cache-control",
            "unknown",
            "",
        )
        return [[s] for s in sorted({v for b in bases for v in (b, b.upper(), b.title())})]
    if name == "is_int_palindrome":
        return [[n] for n in [*range(-10, 121), 121, 1221, 123456, 2147447412]]
    if name == "sum_of_ap_series":
        return [list(t) for t in product((-9, 0, 1, 8), (-5, 0, 1, 3), (1, 2, 5, 24))]
    raise ValueError(name)
