import unittest
from compiler.pipeline import compile_code
from compiler.runtime import run_code, available_runtimes
from tests.test_suite import EXAMPLES


class LanguageFrontendTests(unittest.TestCase):
    def test_each_language_produces_six_stages(self):
        for language, source in EXAMPLES.items():
            with self.subTest(language=language):
                result = compile_code(source, language)
                self.assertEqual(len(result["stages"]), 6)
                self.assertEqual([stage["name"] for stage in result["stages"]], [
                    "Lexical Analysis", "Syntax Analysis", "Semantic Analysis",
                    "Intermediate Code Generation", "Code Optimization", "Target Code Generation"])
                self.assertTrue(all(stage["status"] == "success" for stage in result["stages"][:2]))
                self.assertIn(result["stages"][2]["status"], ("success", "partial"))
                full = language in ("python", "c", "cpp")      # c/cpp: built-in subset compiler produces real TAC
                self.assertEqual(result["stages"][3]["status"], "success" if full else "partial")
                self.assertEqual(result["stages"][4]["status"], "success" if full else "partial")
                self.assertEqual(result["stages"][5]["status"], "success")
                self.assertTrue(result["ast_tree"].get("children"))
                self.assertTrue(result["tokens"])

    def test_each_language_rejects_invalid_syntax(self):
        invalid = {
            "python": "def broken(:\\n pass",
            "c": "int main( { return 0; }",
            "cpp": "int main( { return 0; }",
            "java": "public class Main { void x( }",
            "javascript": "function ( {",
        }
        for language, source in invalid.items():
            with self.subTest(language=language):
                with self.assertRaises((SyntaxError, RuntimeError)):
                    compile_code(source, language)

    def test_real_runtimes_execute_examples_when_available(self):
        installed = available_runtimes()
        for language, source in EXAMPLES.items():
            with self.subTest(language=language):
                if not installed[language]["available"]:
                    self.skipTest(f"{language} toolchain is not installed")
                result = run_code(source, language)
                self.assertTrue(result["success"], result["stderr"])
                self.assertEqual(result["exit_code"], 0)


    def test_java_ast_has_real_nested_nodes_and_symbol_entries(self):
        source = """public class Main {
            static int calculateSum(int n) {
                int total = 0;
                for (int i = 1; i <= n; i++) { total += i; }
                return total;
            }
            public static void main(String[] args) {
                int[] numbers = {1, 2, 3, 4, 5};
                for (int num : numbers) { System.out.println(num); }
                int result = calculateSum(5);
                if (result == 15) { System.out.println("Test Passed!"); }
                else { System.out.println("Test Failed!"); }
            }
        }"""
        result = compile_code(source, "java")
        self.assertEqual(result["ast_tree"]["name"], "CompilationUnit")
        self.assertIn("calculateSum", result["symbol_table"])
        self.assertIn("numbers", result["symbol_table"])
        self.assertTrue(any(line.strip().startswith("FOR ") for line in result["tac"]))
        self.assertTrue(result["target_code"]["instructions"])


if __name__ == "__main__":
    unittest.main()
