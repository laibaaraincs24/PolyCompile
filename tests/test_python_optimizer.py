import ast
import unittest
from compiler.optimization.python_optimizer import optimize_python
from compiler.pipeline import compile_code


class PythonOptimizerTests(unittest.TestCase):
    def test_constant_folding_and_propagation_are_applied(self):
        result = compile_code("x = 2 + 3 * 4\ny = x + 1\nprint(y)\n", "python")
        self.assertIn("x = 14", result["optimized_tac"])
        self.assertIn("y = 15", result["optimized_tac"])
        self.assertGreater(result["optimization_report"]["constant_folding"], 0)
        self.assertGreater(result["optimization_report"]["constant_propagation"], 0)
        self.assertLess(len(result["optimized_tac"]), len(result["tac"]))

    def test_dead_local_assignment_removed_inside_function(self):
        tree = ast.parse("def f(a):\n    unused = 99\n    return a + 1\n")
        optimized, report = optimize_python(tree)
        self.assertEqual(report["dead_code_elimination"], 1)
        self.assertNotIn("unused", ast.unparse(optimized))

    def test_division_by_zero_expression_is_not_folded(self):
        tree = ast.parse("x = 1 / 0")
        optimized, report = optimize_python(tree)
        self.assertEqual(report["constant_folding"], 0)
        self.assertEqual(ast.unparse(optimized), "x = 1 / 0")


if __name__ == "__main__":
    unittest.main()
