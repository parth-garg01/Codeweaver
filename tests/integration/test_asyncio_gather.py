"""Compare ordered Python coroutine results and exceptions with generated promises."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codeweaver.backends.typescript.module import generate_module
from codeweaver.frontends.python import parse_source
from codeweaver.pipeline import run_batch

LIB = """import asyncio as aio
from asyncio import gather as join

async def value(x: int) -> int:
    return x

async def delayed(x: int) -> int:
    return await value(x)

async def failure() -> int:
    raise ValueError("bad input")

async def collected():
    return await join(delayed(3), failure(), value(7), return_exceptions=True)

async def empty():
    return await aio.gather(return_exceptions=True)

async def propagated():
    return await aio.gather(failure(), value(4), return_exceptions=False)
"""


class GatherTests(unittest.TestCase):
    def test_reject_unsupported_uses(self):
        for use in (
            "await aio.gather(f(), return_exceptions=flag)",
            "await aio.gather(f(), return_exceptions=1)",
            "await aio.gather(*tasks)",
            "await aio.gather(f(), extra=True)",
            "aio.gather(f())",
            "await aio.sleep(1)",
        ):
            with self.subTest(use=use):
                source = f"import asyncio as aio\nasync def group():\n    return {use}\n"
                result = generate_module(parse_source(source, "lib.py").module)
                self.assertEqual([gap.source_kind for gap in result.gaps], ["asyncio"])
                self.assertNotIn('from "asyncio"', result.contents)
                self.assertNotIn("globalThis.Promise.", result.contents)

    def test_shadowed_name_is_not_rewritten(self):
        text = "from asyncio import gather as join\nasync def f(join):\n    return await join()\n"
        result = generate_module(parse_source(text, "lib.py").module)
        self.assertEqual(result.unsupported_count, 1)
        self.assertNotIn("globalThis.Promise.", result.contents)

    @unittest.skipUnless(shutil.which("tsc") and shutil.which("node"), "needs TypeScript")
    def test_ordered_failures_and_propagation(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "source", Path(tmp) / "output"
            src.mkdir()
            (src / "lib.py").write_text(LIB)
            result = run_batch(src, out, ["typescript"])["typescript"]
            self.assertFalse(result.report.validation.has_failures, result.report.to_dict())
            self.assertEqual(result.report.unsupported_total, 0)
            self.assertIn("CW0679", {d.code for d in result.report.warnings})
            script = """import asyncio,json
from lib import collected, empty, propagated
values = asyncio.run(collected())
try:
    asyncio.run(propagated())
except ValueError as error:
    print(json.dumps([[str(v) if isinstance(v,Exception) else v for v in values],
                      asyncio.run(empty()), str(error)]))
"""
            python = subprocess.run(
                [sys.executable, "-c", script],
                cwd=src,
                timeout=10,
                capture_output=True,
                text=True,
                check=True,
            )
            ts = out / "typescript"
            subprocess.run(["tsc", "--noEmit", "false"], cwd=ts, timeout=30, check=True)
            script = """import {collected,empty,propagated} from './lib.js';
const values = await collected();
try { await propagated(); }
catch (error) {
    console.log(JSON.stringify([values.map(v=>v instanceof Error?v.message:v),await empty(),error.message]));
}
"""
            node = subprocess.run(
                ["node", "--input-type=module", "-e", script],
                cwd=ts,
                timeout=10,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(json.loads(python.stdout), [[3, "bad input", 7], [], "bad input"])
            self.assertEqual(json.loads(node.stdout), json.loads(python.stdout))
