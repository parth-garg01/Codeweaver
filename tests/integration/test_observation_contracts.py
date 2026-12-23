import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.observations import execute


class ReturnContractTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and shutil.which("tsc"), "needs TypeScript")
    def test_sync_result_cannot_certify_async_contract(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib.ts").write_text("export function subject(x: number) { return x; }")
            contract = {"arguments": ["int"], "returns": "int", "async": True}
            with self.assertRaisesRegex(ValueError, "expected Promise"):
                execute(root, {"lib.ts": ""}, "typescript", "subject", contract, [[3]])

    @unittest.skipUnless(shutil.which("java") and shutil.which("javac"), "needs Java")
    def test_void_overload_with_other_parameters_cannot_mask_value(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Lib.java").write_text(
                "class Lib { static long subject(long x){return x;} static void subject(){} }"
            )
            contract = {"arguments": ["int"], "returns": "None", "async": False}
            with self.assertRaisesRegex(ValueError, "expected void"):
                execute(root, {"Lib.java": ""}, "java", "subject", contract, [[3]])
