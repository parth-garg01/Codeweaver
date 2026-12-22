"""Run trusted arithmetic fixtures through both candidates and replay every winner."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.integration.test_language_matrix import fixture

from codeweaver.probes import verify
from codeweaver.tuning import tune
from codeweaver.validation import ExecutionPolicy

EXPRESSION = "(x+y)*(x+y)-(x+y)"
C_FUNCTION = "int score(int x, int y) { return " + EXPRESSION + "; }"
LIBRARIES = {
    "c": C_FUNCTION,
    "cpp": C_FUNCTION,
    "java": "class Mathbox { public static " + C_FUNCTION + " }",
    "typescript": "export function score(x:number,y:number):number { return " + EXPRESSION + "; }",
    "python": "def score(x: int, y: int) -> int:\n    return " + EXPRESSION + "\n",
}
CASES = [[1, 2], [0, 0], [-3, 2], [-10, 20]]


def main() -> None:
    policy = ExecutionPolicy(allow_tests=True)
    with TemporaryDirectory() as tmp:
        for source in LIBRARIES:
            root = Path(tmp) / source
            fixture(root, source, LIBRARIES)
            for target in LIBRARIES:
                if target == source:
                    continue
                pair = f"{source}->{target}"
                out = Path(tmp) / pair
                result = tune(root, out, source, target, "score", CASES, policy)
                replay = verify(root, out, policy)
                print(json.dumps({"pair": pair, "replay": replay, **result}), flush=True)
                if replay["behavior"] != "matched" or any(
                    "rejected" in score for score in result["candidates"].values()
                ):
                    raise RuntimeError(f"{pair} failed")


if __name__ == "__main__":
    main()
