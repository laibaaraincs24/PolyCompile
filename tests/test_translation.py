import unittest
from compiler.translation import translate_all


class CrossLanguageTranslationTests(unittest.TestCase):
    def test_python_scalar_program_translates_to_all_five(self):
        source = "x = 10\ny = x + 20\nprint(y)"
        result = translate_all(source, "python")
        self.assertEqual(result["statement_count"], 3)
        self.assertEqual(set(result["translations"]), {"python", "c", "cpp", "java", "javascript"})
        for target in result["translations"].values():
            self.assertEqual(target["status"], "success")
            self.assertTrue(target["code"].strip())

    def test_c_scalar_program_translates_to_all_five(self):
        source = 'int x = 10;\nint y = x + 20;\nprintf("%d", y);'
        result = translate_all(source, "c")
        self.assertEqual(result["statement_count"], 3)
        self.assertTrue(all(item["code"].strip() for item in result["translations"].values()))

    def test_unsupported_construct_is_reported(self):
        result = translate_all("for i in range(3):\n    print(i)", "python")
        self.assertTrue(any(item["issues"] for item in result["translations"].values()))


if __name__ == "__main__":
    unittest.main()
