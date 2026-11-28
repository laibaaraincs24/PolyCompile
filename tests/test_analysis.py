"""Stage-stop behaviour, partial AST and optimization source view."""
import unittest
from compiler.analysis import analyze_code


def names(tree):
    out = []
    def walk(n):
        out.append(n.get("name"))
        for c in n.get("children", []): walk(c)
    walk(tree); return out


class StageStopTests(unittest.TestCase):
    def test_valid_program_runs_all_stages(self):
        r = analyze_code("x = 1 + 2\nprint(x)\n", "python")
        self.assertEqual(r["status"], "success")
        self.assertEqual([s["status"] for s in r["stages"]], ["success"] * 6)

    def test_python_syntax_error_stops_at_stage_2_with_partial_tree(self):
        r = analyze_code("x = 1\ny = 2\ntotal = add(x, y\nprint(total)\n", "python")
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error"]["stage_index"], 1)
        self.assertEqual(r["error"]["line"], 3)
        self.assertEqual([s["status"] for s in r["stages"]], ["success", "error"] + ["skipped"] * 4)
        tree = names(r["ast_tree"])
        self.assertTrue(r["ast_partial"])
        self.assertTrue(any("Syntax error" in n for n in tree))      # error node ends the tree
        self.assertNotIn("Call: print", tree)                        # nothing after the error was parsed

    def test_python_lexical_error_stops_at_stage_1(self):
        r = analyze_code('x = 5\nname = "Ali\nprint(name)\n', "python")
        self.assertEqual(r["error"]["stage_index"], 0)
        self.assertEqual([s["status"] for s in r["stages"]][:2], ["error", "skipped"])

    def test_python_undefined_name_is_semantic_error_with_suggestion(self):
        r = analyze_code("price = 100\nprint(pric + 1)\n", "python")
        self.assertEqual(r["error"]["stage_index"], 2)
        self.assertEqual(r["error"]["line"], 2)
        self.assertIn("price", r["error"]["hint"])
        self.assertEqual([s["status"] for s in r["stages"]][:3], ["success", "success", "error"])

    def test_python_valid_names_are_not_flagged(self):
        src = "import math\nsq = [v * v for v in range(3)]\ntry:\n    pass\nexcept Exception as e:\n    print(e)\nprint(sq, math.pi)\n"
        self.assertEqual(analyze_code(src, "python")["status"], "success")

    def test_c_missing_semicolon_partial_tree_and_column(self):
        src = '#include <stdio.h>\nint main() {\n    int x = 1;\n    printf("%d", x)\n    return 0;\n}\n'
        r = analyze_code(src, "c")
        self.assertEqual(r["error"]["stage_index"], 1)
        self.assertEqual(r["error"]["line"], 4)          # the statement that lacks its ";"
        self.assertIsNotNone(r["error"]["column"])
        self.assertIn("VarDecl", names(r["ast_tree"]))
        self.assertNotIn("ReturnStmt", names(r["ast_tree"]))

    def test_c_undeclared_variable_is_semantic_stage(self):
        r = analyze_code('#include <stdio.h>\nint main() {\n    int count = 1;\n    printf("%d", cont);\n    return 0;\n}\n', "c")
        self.assertEqual(r["error"]["stage_index"], 2)
        self.assertIn("count", r["error"]["hint"])
        self.assertEqual(r["stages"][3]["status"], "skipped")

    def test_c_unterminated_string_is_lexical(self):
        r = analyze_code('#include <stdio.h>\nint main() {\n    printf("hi);\n    return 0;\n}\n', "c")
        self.assertEqual(r["error"]["stage_index"], 0)

    def test_empty_source_is_rejected(self):
        with self.assertRaises(ValueError): analyze_code("   ", "python")


class OptimizationViewTests(unittest.TestCase):
    PY = ("def f(a):\n    unused = 99\n    k = 2 * 3\n    return a + 1\n    print('never')\n\n"
          "x = 4 * 5\nif 1 > 2:\n    print('dead')\nelse:\n    print('alive')\nprint(x, f(1))\n")

    def test_python_source_view_marks_removed_and_modified_lines(self):
        sv = analyze_code(self.PY, "python")["source_view"]
        status = {l["no"]: l["status"] for l in sv["lines"]}
        self.assertEqual(status[2], "removed")        # dead assignment
        self.assertEqual(status[3], "removed")        # k is never used
        self.assertEqual(status[5], "removed")        # after return
        self.assertEqual(status[7], "modified")       # 4 * 5 -> 20
        self.assertEqual(status[8], "removed")        # if 1 > 2
        self.assertEqual(status[10], "removed")       # else:
        self.assertEqual(status[11], "kept")
        self.assertLess(sv["stats"]["code_lines_after"], sv["stats"]["code_lines_before"])
        self.assertTrue(sv["events"])

    def test_python_optimizer_does_not_mutate_original_tree(self):
        import ast
        from compiler.optimization.python_optimizer import optimize_python
        tree = ast.parse("x = 2 * 3\n")
        optimize_python(tree)
        self.assertEqual(ast.unparse(tree), "x = 2 * 3")

    def test_c_source_view_maps_tac_back_to_lines(self):
        src = ('#include <stdio.h>\nint main() {\n    int a = 2 * 3;\n    int dead = 99;\n    int b = a + 4;\n'
               '    if (0) {\n        printf("never\\n");\n    }\n    printf("%d\\n", b);\n    return 0;\n}\n')
        r = analyze_code(src, "c")
        status = {l["no"]: l["status"] for l in r["source_view"]["lines"]}
        self.assertEqual(status[4], "removed")
        self.assertEqual(status[6], "removed")
        self.assertEqual(status[7], "removed")
        self.assertEqual(status[9], "modified")       # printf now prints the constant
        self.assertEqual(status[10], "kept")
        self.assertTrue(all(row["status"] in ("kept", "changed", "removed") for row in r["ir_diff"]))


if __name__ == "__main__":
    unittest.main()
