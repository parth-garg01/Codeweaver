import unittest

from codeweaver.ir.declarations import IRImport, IRModule
from codeweaver.transforms.inference import inference_order


class InferenceOrderTests(unittest.TestCase):
    def test_deep_chain(self) -> None:
        modules = [IRModule(str(i), imports=[IRImport(str(i + 1))]) for i in range(2500)]
        self.assertEqual(inference_order(modules), modules[::-1])

    def test_cycle_with_shared_dependency(self) -> None:
        a = IRModule("a", imports=[IRImport("b"), IRImport("c")])
        b = IRModule("b", imports=[IRImport("a"), IRImport("c")])
        c = IRModule("c")
        self.assertEqual(inference_order([a, b, c]), [c, b, a])
