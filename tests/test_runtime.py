"""Smoke tests for real language runtime integration (requires local toolchains)."""
import unittest
from compiler.runtime import run_code, available_runtimes

PROGRAMS = {
    "python": 'for i in range(3):\n    print(i * 2)\n',
    "javascript": 'for (let i = 0; i < 3; i++) console.log(i * 2);',
    "c": '#include <stdio.h>\nint main(void) { for (int i=0; i<3; i++) printf("%d\\n", i*2); return 0; }',
    "cpp": '#include <iostream>\nusing namespace std;\nint main() { for (int i=0; i<3; i++) cout << i*2 << endl; return 0; }',
    "java": 'public class Main { public static void main(String[] args) { for (int i=0; i<3; i++) System.out.println(i*2); } }',
}

class RuntimeSmokeTests(unittest.TestCase):
    def test_available_toolchains_run_loop_programs(self):
        available = available_runtimes()
        for language, source in PROGRAMS.items():
            with self.subTest(language=language):
                if not available[language]["available"]:
                    self.skipTest(f"{language} toolchain is not installed")
                result = run_code(source, language)
                self.assertTrue(result["success"], result["stderr"])
                self.assertEqual(result["stdout"].strip(), "0\n2\n4")

    def test_rejects_unknown_language(self):
        with self.assertRaises(ValueError):
            run_code("print(1)", "ruby")

if __name__ == "__main__":
    unittest.main(verbosity=2)
