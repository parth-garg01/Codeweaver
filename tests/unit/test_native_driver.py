import unittest

from codeweaver.frontends.portable import PortableFrontend


class DriverTests(unittest.TestCase):
    def parse(self, source, language="c"):
        return PortableFrontend(language, "test", ()).parse_module(source, "input")

    def test_driver_with_loop_and_assertions(self):
        result = self.parse(r"""#include <math.h>
#include <assert.h>
#define LIMIT 3
double run(double x) {
    int n=0;
    double half;
    while (n < LIMIT) {
        half=x / 2;
        x=half;
        n++;
    }
    return x;
}
static void check(void){ assert(fabs(run(12.0)-1.5)<0.1); }
int main(void){ check(); return 0; }""")
        self.assertTrue(result.ok)
        ns = {"__name__": "__main__"}
        exec(result.module.meta["portablePython"], ns)
        self.assertEqual(ns["run"](-24), -3)

    def test_reject_unsupported_driver(self):
        for source in (
            "#include <stdlib.h>\nint main(){return 0;}",
            "#include <stdio.h>\nint main(){return 2;}",
            "#include <stdio.h>\ndouble f(){return 5 / 2;} int main(){return 0;}",
            '#include <stdio.h>\nint main(){printf("%s");return 0;}',
            "#include <stdio.h>\ndouble f(){double x;return x;}int main(){return 0;}",
            "#include <stdio.h>\nint main(){return 0;} int other(){return 0;}",
        ):
            self.assertFalse(self.parse(source).ok, source)

    def test_cpp_print(self):
        parsed = self.parse(
            '#include <iostream>\ndouble f(double a){return a;} int main(){std::cout << "value = " << f(3.5) << std::endl;return 0;}',
            "cpp",
        )
        self.assertIn("print('value =', f(3.5))", parsed.module.meta["portablePython"])
