"""Tests for the built-in C / C++ subset compiler: loops, printf/cout, semantic errors,
and differential checks of the VM (optimized and unoptimized) against the real compiler."""
import shutil
import unittest
from compiler.c_family import compile_c_family, Unsupported, SemanticError
from compiler.c_family.vm import run_tac
from compiler.pipeline import compile_code
from compiler.runtime import run_code

C_PROGRAMS = {
"for_sum": r'''#include <stdio.h>
int main() {
    int sum = 0;
    for (int i = 1; i <= 10; i++) sum += i;
    printf("sum = %d\n", sum);
    return 0;
}''',
"while_countdown": r'''#include <stdio.h>
int main(void) {
    int n = 5;
    while (n > 0) { printf("%d ", n); n--; }
    printf("liftoff\n");
    return 0;
}''',
"do_while_runs_once": r'''#include <stdio.h>
int main() {
    int x = 100;
    do { printf("x=%d\n", x); x++; } while (x < 10);
    return 0;
}''',
"nested_loops_table": r'''#include <stdio.h>
int main() {
    for (int i = 1; i <= 3; i++) {
        for (int j = 1; j <= 3; j++) printf("%d\t", i * j);
        printf("\n");
    }
    return 0;
}''',
"break_continue": r'''#include <stdio.h>
int main() {
    for (int i = 0; i < 20; i++) {
        if (i % 2 == 0) continue;
        if (i > 11) break;
        printf("%d,", i);
    }
    printf("\n");
    int k = 0;
    while (1) { k += 3; if (k > 10) break; }
    printf("k=%d\n", k);
    return 0;
}''',
"continue_in_do_while": r'''#include <stdio.h>
int main() {
    int i = 0, odd = 0;
    do { i++; if (i % 2 == 0) continue; odd += i; } while (i < 9);
    printf("odd=%d\n", odd);
    return 0;
}''',
"arrays_and_loops": r'''#include <stdio.h>
int main() {
    int values[] = {3, 1, 4, 1, 5, 9, 2, 6};
    int n = 8, max = values[0];
    for (int i = 1; i < n; i++) if (values[i] > max) max = values[i];
    printf("max=%d\n", max);
    int squares[5];
    for (int i = 0; i < 5; i++) squares[i] = i * i;
    for (int i = 0; i < 5; i++) printf("%d ", squares[i]);
    printf("\n");
    return 0;
}''',
"functions_and_recursion": r'''#include <stdio.h>
int square(int v) { return v * v; }
int fact(int n) { if (n <= 1) return 1; return n * fact(n - 1); }
int main() {
    for (int i = 1; i <= 5; i++) printf("%d -> %d, %d!\n", i, square(i), fact(i));
    return 0;
}''',
"int_division_and_doubles": r'''#include <stdio.h>
int main() {
    int a = 7, b = 2;
    double d = 7;
    printf("%d %d %d %d\n", a / b, a % b, -a / b, -a % b);
    printf("%.2f %.1f\n", d / b, (double)a / b);
    double total = 0;
    for (int i = 1; i <= 4; i++) total += i / 2.0;
    printf("total=%.2f\n", total);
    int trunc = 9.99;
    printf("%d\n", trunc);
    return 0;
}''',
"short_circuit_logic": r'''#include <stdio.h>
int hits = 0;
''' .replace("int hits = 0;\n", "") + r'''
int touch(int v) { printf("touch(%d) ", v); return v; }
int main() {
    int a = 0, b = 5;
    if (a && touch(1)) printf("A");
    if (b || touch(2)) printf("B");
    if (a || touch(3)) printf("C");
    if (!a && b > 3) printf("D");
    int both = (a < 1) && (b > 4);
    int either = (a > 1) || (b > 100);
    printf("\n%d %d\n", both, either);
    return 0;
}''',
"increments_and_compound": r'''#include <stdio.h>
int main() {
    int i = 5, a, b;
    a = i++; b = ++i;
    printf("%d %d %d\n", a, b, i);
    i -= 2; i *= 3; i /= 4; i %= 5;
    printf("%d\n", i);
    int arr[3] = {1, 2, 3};
    arr[1] += 10; arr[2]++;
    printf("%d %d %d\n", arr[0], arr[1], arr[2]);
    return 0;
}''',
"chars": r'''#include <stdio.h>
int main() {
    char c = 'a';
    for (int i = 0; i < 5; i++) printf("%c", c + i);
    printf("\n%d %c\n", 'A', 66);
    putchar('!'); putchar('\n');
    puts("done");
    return 0;
}''',
"constant_folding_target": r'''#include <stdio.h>
int main() {
    int width = 4 * 5;
    int unused = 99;
    int area = width * (2 + 3);
    printf("%d\n", area);
    return 0;
}''',
"shadowing_scopes": r'''#include <stdio.h>
int main() {
    int x = 1;
    { int x = 2; printf("%d ", x); }
    for (int x = 10; x < 12; x++) printf("%d ", x);
    printf("%d\n", x);
    return 0;
}''',
"while_with_compound_condition": r'''#include <stdio.h>
int main() {
    int i = 0, j = 10;
    while (i < j && j - i > 2) { i++; j--; }
    printf("%d %d\n", i, j);
    for (int a = 0, b = 5; a < b; a++, b--) printf("(%d,%d)", a, b);
    printf("\n");
    for (;;) { i++; if (i > 7) break; }
    printf("%d\n", i);
    return 0;
}''',
"printf_formats": r'''#include <stdio.h>
int main() {
    printf("[%5d][%-5d][%05d][%x][%X][%o][%%]\n", 42, 42, 42, 255, 255, 8);
    printf("[%8.3f][%e][%g]\n", 3.14159, 1234.5, 0.0001);
    printf("%ld %lld %u\n", 5, 6, 7);
    return 0;
}''',
}

CPP_PROGRAMS = {
"cout_loops": r'''#include <iostream>
using namespace std;
int main() {
    for (int i = 1; i <= 5; i++) cout << i << " squared = " << i * i << endl;
    int n = 3;
    while (n > 0) { cout << n << " "; n--; }
    cout << endl;
    int k = 0;
    do { cout << "k" << k << ' '; k++; } while (k < 3);
    cout << "\n";
    return 0;
}''',
"std_qualified": r'''#include <iostream>
int main() {
    for (int i = 0; i < 3; ++i) std::cout << "i=" << i << std::endl;
    std::cout << "bye\n";
    return 0;
}''',
"doubles_and_bools": r'''#include <iostream>
using namespace std;
int main() {
    double x = 2.5; int n = 7;
    cout << x * 2 << " " << n / 2 << " " << n / 2.0 << " " << 1.0 / 3 << endl;
    cout << (n > 3) << (n < 3) << " " << true << endl;
    char c = 'z';
    cout << c << " " << (int)c << " " << 'q' << endl;
    return 0;
}''',
"function_with_loop": r'''#include <iostream>
using namespace std;
int sumTo(int n) {
    int total = 0;
    for (int i = 1; i <= n; i++) total += i;
    return total;
}
void banner(int times) { for (int i = 0; i < times; i++) cout << "*"; cout << endl; }
int main() {
    banner(4);
    cout << "sum(10) = " << sumTo(10) << endl;
    return 0;
}''',
"cpp_stdio_and_bool": r'''#include <cstdio>
#include <iostream>
using namespace std;
int main() {
    bool flag = true; int c = 0;
    while (flag) { c++; if (c == 4) flag = false; }
    printf("%d\n", c);
    cout << c << endl;
    return 0;
}''',
}

HAS_GCC = bool(shutil.which("gcc")); HAS_GPP = bool(shutil.which("g++"))


def sim(source, language, optimized):
    result = compile_c_family(source, language)
    lines = result["optimized_tac"] if optimized else result["tac"]
    out = run_tac(lines)
    assert out["error"] is None, out
    return out


class DifferentialTests(unittest.TestCase):
    """The VM must print exactly what the real compiler's binary prints."""

    def _check(self, programs, language, available):
        if not available: self.skipTest("native compiler not installed")
        for name, source in programs.items():
            real = run_code(source, language)
            self.assertTrue(real["success"], f"{name}: {real['stderr']}")
            for optimized in (False, True):
                with self.subTest(program=name, optimized=optimized):
                    self.assertEqual(sim(source, language, optimized)["output"], real["stdout"])

    def test_c_programs(self): self._check(C_PROGRAMS, "c", HAS_GCC)
    def test_cpp_programs(self): self._check(CPP_PROGRAMS, "cpp", HAS_GPP)


class LoopLoweringTests(unittest.TestCase):
    def test_for_loop_becomes_labels_and_back_edge(self):
        tac = compile_c_family(C_PROGRAMS["for_sum"], "c")["tac"]
        self.assertTrue(any(x.startswith("IF_FALSE") for x in tac))
        self.assertTrue(any(x.startswith("GOTO") for x in tac))
        labels = [x for x in tac if x.endswith(":")]
        self.assertGreaterEqual(len(labels), 2)

    def test_do_while_tests_condition_at_bottom(self):
        tac = compile_c_family(C_PROGRAMS["do_while_runs_once"], "c")["tac"]
        self.assertTrue(any(x.startswith("IF_TRUE") for x in tac))

    def test_loop_counts_reported(self):
        r = compile_c_family(C_PROGRAMS["break_continue"], "c")
        self.assertEqual(r["loops"]["for"], 1); self.assertEqual(r["loops"]["while"], 1)

    def test_optimizer_never_propagates_into_loop_header(self):
        tac = compile_c_family(C_PROGRAMS["for_sum"], "c")["optimized_tac"]
        self.assertTrue(any("LTE" in x and "i" in x for x in tac), "loop condition must still test the variable")

    def test_optimizer_folds_constants_and_drops_dead_stores(self):
        r = compile_c_family(C_PROGRAMS["constant_folding_target"], "c")
        text = "\n".join(r["optimized_tac"])
        self.assertIn("100", text.replace("area = 100", "100"))
        self.assertNotIn("unused", text)
        self.assertGreater(r["optimization_report"]["constant_folding"], 0)
        self.assertGreater(r["optimization_report"]["dead_code_elimination"], 0)

    def test_constant_true_branch_is_folded(self):
        src = '#include <stdio.h>\nint main(){ if (1) printf("y"); else printf("n"); while (0) printf("z"); return 0; }'
        r = compile_c_family(src, "c")
        self.assertEqual(run_tac(r["optimized_tac"])["output"], "y")
        self.assertGreater(r["optimization_report"]["branch_folding"], 0)


class RequiredFeatureTests(unittest.TestCase):
    def test_c_support_include_main_printf_return(self):
        r = compile_code('#include <stdio.h>\nint main() { printf("hi\\n"); return 0; }', "c")
        self.assertEqual(r["frontend_mode"], "builtin-subset")
        self.assertEqual(len(r["stages"]), 6)
        self.assertTrue(all(s["status"] == "success" for s in r["stages"]))
        self.assertEqual(r["target_code"]["simulated_output"], "hi\n")
        self.assertTrue(any(l.startswith("RETURN 0") for l in r["tac"]))

    def test_cpp_support_iostream_using_cout_return(self):
        src = '#include <iostream>\nusing namespace std;\nint main() { cout << "hi" << endl; return 0; }'
        r = compile_code(src, "cpp")
        self.assertEqual(r["frontend_mode"], "builtin-subset")
        self.assertTrue(all(s["status"] == "success" for s in r["stages"]))
        self.assertEqual(r["target_code"]["simulated_output"], "hi\n")

    def test_main_with_void_param_and_missing_return_are_accepted(self):
        r = compile_code('#include <stdio.h>\nint main(void) { printf("x"); }', "c")
        self.assertEqual(r["target_code"]["simulated_output"], "x")
        self.assertTrue(any(i["severity"] == "info" for i in r["semantic_report"]["issues"]))

    def test_unsupported_features_fall_back_to_native_toolchain(self):
        src = '#include <iostream>\n#include <vector>\nusing namespace std;\nint main(){ vector<int> v{1,2}; for (int x : v) cout << x; return 0; }'
        r = compile_code(src, "cpp")
        self.assertEqual(r["frontend_mode"], "native-toolchain")
        self.assertTrue(r["native_fallback_reason"])


class DiagnosticsTests(unittest.TestCase):
    def assertSemantic(self, src, language, fragment):
        with self.assertRaises(SemanticError) as ctx: compile_c_family(src, language)
        self.assertIn(fragment, str(ctx.exception))

    def test_missing_stdio_include(self):
        self.assertSemantic('int main(){ printf("x"); return 0; }', "c", "stdio.h")

    def test_missing_iostream_include(self):
        self.assertSemantic('using namespace std;\nint main(){ cout << 1; return 0; }', "cpp", "iostream")

    def test_cout_without_using_namespace(self):
        self.assertSemantic('#include <iostream>\nint main(){ cout << 1; return 0; }', "cpp", "using namespace std")

    def test_endl_without_using_namespace(self):
        self.assertSemantic('#include <iostream>\nint main(){ std::cout << 1 << endl; return 0; }', "cpp", "endl")

    def test_undeclared_variable_in_loop(self):
        self.assertSemantic('#include <stdio.h>\nint main(){ for (i = 0; i < 3; i++) printf("x"); return 0; }', "c", "'i' was not declared")

    def test_loop_variable_not_visible_after_loop(self):
        self.assertSemantic('#include <stdio.h>\nint main(){ for (int i = 0; i < 3; i++) {} printf("%d", i); return 0; }', "c", "'i' was not declared")

    def test_break_outside_loop(self):
        self.assertSemantic('int main(){ break; return 0; }', "c", "not within a loop")

    def test_redeclaration(self):
        self.assertSemantic('int main(){ int a = 1; int a = 2; return 0; }', "c", "redeclaration")

    def test_missing_main(self):
        self.assertSemantic('#include <stdio.h>\nint helper(){ return 1; }', "c", "main")

    def test_modulo_on_double(self):
        self.assertSemantic('int main(){ double d = 5.0; int x = d % 2; return 0; }', "c", "%")

    def test_wrong_argument_count(self):
        self.assertSemantic('int f(int a){ return a; }\nint main(){ f(1, 2); return 0; }', "c", "expects 1")

    def test_infinite_loop_warning(self):
        r = compile_c_family('int main(){ while (1) { } return 0; }', "c")
        self.assertTrue(any("infinite" in i["message"] for i in r["semantic_report"]["issues"]))
        self.assertIsNotNone(r["target"]["simulation"]["error"])      # VM stops at its step limit

    def test_syntax_errors_have_line_numbers(self):
        for src in ('#include <stdio.h>\nint main() {\n    printf("x")\n    return 0;\n}', 'int main( { return 0; }',
                    'int main() { for (int i = 0; i < 3; i++ { } return 0; }', 'int main() { while (1 { } }'):
            with self.subTest(src=src):
                with self.assertRaises(SyntaxError) as ctx: compile_c_family(src, "c")
                self.assertIn("line", str(ctx.exception))

    def test_pipeline_rejects_invalid_code_with_friendly_message(self):
        with self.assertRaises(SyntaxError) as ctx:
            compile_code('#include <stdio.h>\nint main() {\n    printf("x")\n    return 0;\n}', "c")
        self.assertIn("expected ';'", str(ctx.exception))
        self.assertIn("line 3", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
