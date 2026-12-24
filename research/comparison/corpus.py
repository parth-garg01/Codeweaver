"""Minimized reproducers for regressions from four historical CodeWeaver fixes."""

from dataclasses import dataclass
from itertools import product


@dataclass(frozen=True)
class Defect:
    fixed: str
    source: str
    targets: tuple[str, ...]
    function: str
    program: str
    rows: tuple[tuple, ...]


INTS = (0, 1, -1, 42, -100, 65536, -(2**31), 2**31 - 1)
CHARS = ("A", "2", " ", ".", "!", "é", "\u0301", "🌎")
DEFECTS = (
    Defect(
        "214c05fb024eb3ac9ff44f439106040c83480a76",
        "java",
        ("python", "c", "cpp", "typescript"),
        "score",
        "class Mathbox { static int score(int x, int y) { return x + y; } }\n",
        tuple(product(INTS, repeat=2)),
    ),
    Defect(
        "263213d6ecc158a80eefbf8f8a84565c3d829474",
        "python",
        ("java", "c", "cpp", "typescript"),
        "size",
        "def size(x: str) -> int:\n    return len(x)\n",
        tuple((a + b,) for a, b in product(CHARS, repeat=2)),
    ),
    Defect(
        "d1e576d17ed4f860bdd4d4cc9f7583ba5d233a80",
        "python",
        ("typescript",),
        "rewrite",
        "def rewrite(s: str, old: str, new: str) -> str:\n    return s.replace(old, new).replace('-', '_')\n",
        tuple(
            product(
                ("", "x", "a", "a.a", "a.a.b--", "🌎a", "xy", "-"), ("a", ".", "x", ""), ("_", "$&")
            )
        ),
    ),
    Defect(
        "dcf6545f554d0b56b2fd253f7148695c3d622519",
        "python",
        ("typescript",),
        "rounded",
        "async def rounded(x: float) -> int:\n    return round(x)\n",
        tuple((i / 4,) for i in range(-32, 32)),
    ),
)
