# PolyCompiler — Five-Language Educational Compiler Workspace

PolyCompiler is a local Flask-based coding workspace for Python, C, C++, Java and JavaScript. It provides two deliberately separate workflows:

- **Analyze Stages** performs language-aware lexical and syntax analysis, presents an AST/validated source outline, indexes Python declarations, and visualizes educational IR/optimization/target-code stages.
- **Run Program** invokes the real installed interpreter/compiler and displays stdout, stderr, compile diagnostics, exit status and timeout information. It accepts stdin through the input panel.

## What is actually implemented

| Language | Lexical frontend | Syntax frontend | AST / structure | Runtime |
|---|---|---|---|---|
| Python | CPython `tokenize` | CPython `ast.parse` + `compile` | Python AST | Python 3 |
| C | Built-in lexer (subset) — GCC/Clang scanner for other code | Built-in recursive-descent parser (subset) — GCC/Clang `-std=c11` fallback | Real AST + executable TAC for the subset; Clang AST otherwise | GCC/Clang |
| C++ | Built-in lexer (subset) — GCC/Clang scanner for other code | Built-in recursive-descent parser (subset) — G++/Clang++ `-std=c++17` fallback | Real AST + executable TAC for the subset; Clang AST otherwise | G++/Clang++ |
| Java | Language-aware scanner | JDK `javac` | JDK Compiler Tree API AST dump helper | JDK |
| JavaScript | Language-aware scanner | Node.js `--check` | TypeScript Compiler API AST when available | Node.js |

Python's syntax frontend uses the actual CPython parser. Semantic analysis now runs a conservative Python AST name/scope pass; C/C++ use GCC/Clang compilation diagnostics, Java uses javac type/name resolution, and JavaScript uses Node parsing plus TypeScript's JavaScript checker when `tsc` is installed. These are language-toolchain checks, not one unified cross-language type system.

Python's optimization pass performs conservative constant folding, straight-line constant propagation, and removal of unused pure local assignments inside functions. Its report shows each optimization count and before/after instruction totals. This is an educational subset, not a production optimizer. Java and JavaScript optimization (and C/C++ programs that fall back to the native path) is marked Partial because their current IR is structural rather than executable TAC. Target output is generated for all five languages: Python receives a PolyCompile educational stack-machine instructions; C/C++ programs supported by the built-in subset receive PolyCompile VM stack instructions and simulated output, while C/C++ programs that use the native fallback receive compiler-generated assembly; Java receives JVM bytecode disassembly; and JavaScript receives V8 bytecode diagnostics. The PolyCompile stack machine is educational VM code, not native CPU machine code.

The web report prioritizes short explanations and readable tables. Raw AST, symbol dictionaries, and intermediate instruction listings are tucked into expandable technical-detail sections so they do not overwhelm the normal view.

## C and C++ subset compiler (with loops)

C and C++ programs that stay inside this subset are compiled by PolyCompile's **own** pipeline (`compiler/c_family/`) — all six stages are real, no GCC/Clang needed for *Analyze Stages*:

| | C | C++ |
|---|---|---|
| Header | `#include <stdio.h>` | `#include <iostream>` |
| Namespace | – | `using namespace std;` (or write `std::cout`, `std::endl`) |
| Entry point | `int main()` / `int main(void)` | `int main()` |
| Output | `printf("%d\n", x)`, `puts`, `putchar` | `cout << x << endl` (chained `<<`, `"\n"`, `'c'`) |
| Exit | `return 0;` | `return 0;` |
| **Loops** | `for`, `while`, `do … while`, `break`, `continue`, nested loops, `for(;;)` | same |

Also supported: `int/long/short/char/float/double/bool`, `const`, 1-D arrays (`int a[5]`, `int a[] = {1,2,3}`), functions with scalar parameters (recursion and prototypes), `if/else`, `+ - * / %`, comparisons, `&& || !` (short-circuit), `= += -= *= /= %= ++ --`, casts such as `(double)x`.

How loops are compiled: every loop becomes labels + a conditional jump out of the loop + a `GOTO` back to the loop label (`do-while` tests at the bottom with `IF_TRUE`; `continue` jumps to the step/condition label; `break` to the end label). The optimizer is loop-safe — constants are propagated only inside basic blocks, never across a label.

What the stages show for the subset: tokens → Clang-style AST → semantic report (undeclared names, redeclaration, missing `#include`, missing `using namespace std`, `%` on doubles, wrong argument count, `break` outside a loop, possible infinite loops, printf format mismatches) → three-address code → optimized TAC (constant folding/propagation, branch folding, unreachable code, dead assignments) → stack-machine code plus a **simulated output** produced by the PolyCompile VM.

Anything outside the subset (pointers, `scanf`/`cin`, `vector`, `struct`, `switch`, globals, …) is still handled: the pipeline automatically falls back to the GCC/Clang based analysis, and the result says so (`frontend_mode: "native-toolchain"`). *Run Program* always uses the real compiler. The VM uses unbounded integers (no 32-bit overflow emulation) and stops after 400,000 steps.

## Installation

Requirements: Python 3.10+ and Flask. To run each language, install its runtime/toolchain and put it on `PATH`:

- Python 3 (`python` or `python3`)
- C: GCC or Clang
- C++: G++ or Clang++
- Java: JDK (`javac` and `java`)
- JavaScript: Node.js; TypeScript (`tsc`) enables additional semantic diagnostics

### Windows

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

### macOS / Linux

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The server binds to localhost and runs with Flask debug mode disabled.

## Using the workspace

1. Choose one of the five language cards or the language selector.
2. Load the built-in example or type/paste source code.
3. Use **Analyze Stages** to run lexical/syntax validation and inspect all six teaching panels. Analysis does not execute the source program.
4. Enter optional standard input and use **Run Program** to compile/execute with the local toolchain.
5. Inspect stdout, stderr, exit code and compilation/runtime status separately.

The built-in examples are runnable programs for all five languages. Java's single-file runner expects a package-free `Main` class with `public static void main(String[] args)`.

### Compiler frontend dependencies

- Python: CPython 3.10+.
- C/C++: GCC or Clang for syntax checks; **Clang/Clang++** is used for the structured AST dump.
- Java: a full JDK (`java` and `javac`); the Java AST adapter uses the public `com.sun.source.tree` compiler API.
- JavaScript: Node.js plus the TypeScript compiler API (`npm install -g typescript`) for structured JavaScript AST extraction.

## Tests

Run the frontend test bench:

```bash
python -m tests.test_suite
```

Run unit tests:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

The suite covers valid and invalid syntax for all five language frontends, and runtime smoke tests exercise available toolchains. A runtime test is skipped when its toolchain is unavailable. Do not interpret these smoke tests as exhaustive language conformance tests.

## Runtime and security notes

- Run Program uses argument-list subprocess calls (`shell=False`), isolated temporary working directories, a 12-second process timeout, 128 KB source limit, 64 KB stdin limit, and bounded file-backed output. Temporary directories are cleaned automatically.
- These controls are operational safeguards, **not an operating-system security sandbox**. POSIX file-size/core limits are best-effort resource limits; Windows does not receive an equivalent OS sandbox from this application.
- Arbitrary code can access the host account, files, network and installed tools. Only run code you trust. Never expose this development server to the public internet or offer it as a multi-user hosted execution service without a dedicated container/VM sandbox, resource quotas, network isolation and privilege separation.
- The app does not bundle compilers/interpreters. Visit `/runtimes` to see detected tools.

## Project structure

```text
PolyCompiler_Final_Project/
├── app.py
├── compiler/
│   ├── frontends/              # CPython, Clang, javac Tree API and TypeScript AST frontends
│   │   └── JavaAstDump.java    # JDK compiler-tree JSON adapter
│   ├── pipeline.py             # Six-stage educational analyzer
│   ├── runtime.py              # Real local toolchain runner
│   ├── lexer/ parser/ semantic/ intermediate/ optimization/
│   └── codegen.py              # Legacy educational stack-machine generator
├── examples/                   # Runnable examples for five languages
├── templates/index.html
├── static/css/style.css
├── static/js/script.js
├── tests/
├── README.md
└── START_HERE.txt
```

## Known limitations

- C/C++ ASTs are extracted from Clang JSON dumps; Java ASTs come from the JDK compiler tree API; JavaScript ASTs come from the TypeScript compiler API. These native ASTs are compiler-specific and may include implementation-specific node kinds.
- Python semantic analysis is conservative and reports possible unresolved names; it is not a complete static type checker. C/C++/Java rely on their installed compiler's semantic diagnostics. JavaScript's extra static checks require TypeScript (`tsc`).
- Python common statements are lowered to readable educational three-address-style instructions. C/C++/Java/JavaScript currently receive AST-derived structural IR, not executable language-neutral TAC.
- C/C++/Java/JavaScript optimization remains **Partial** because those stages currently use structural IR rather than executable language-neutral TAC. Python target output is educational stack-machine code; C/C++ assembly, Java bytecode and V8 bytecode are generated by their real toolchains. The Python VM output is not native CPU machine code.
- AST visualization is expandable/collapsible, source-aware and node-limited for large programs; it is not a full IDE-grade graph layout.
- The browser editor is a styled textarea with line numbers and basic indentation assistance, not Monaco/CodeMirror; syntax coloring and language-server completion are not provided.
- This is a local educational application, not a production multi-tenant compiler service.


## Cross-language translation (added)

The Cross-Language Translation panel attempts translation from whichever source language is selected into all five target language modes. The current translator is a deliberately conservative and supports a shared teaching subset: scalar variable declarations, simple assignments, arithmetic/boolean expressions, and basic print statements (`print`, `printf` with a value, `cout` with a single value, `System.out.println`, and `console.log`). It is not a general-purpose transpiler.

Each target is marked **Success**, **Partial**, or **Unsupported**. Any source construct outside the shared subset is listed with its source line instead of being silently rewritten. A Partial result means some statements were translated and some were not. The generated target code is intended as a learning starting point; always inspect it before running, especially when the source uses language-specific features.

The six compiler stages remain six stages. Translation is shown as a separate cross-language panel. Lexical results now include a token-structure tree (not called an AST); syntax results include the parsed AST; semantic results include an AST summary with the symbol/diagnostic inventory; optimization shows before/after AST views when the frontend provides them. Python's optimized AST is generated from the optimizer output. For native frontends without a tree-rewriting optimizer, the before/after AST views are identical and the optimization stage remains Partial as documented above.

## New: stage-stop errors, AST replay & optimization lab
See `docs/NEW_FEATURES.md`. Pick a sample from the dropdown next to **Load Example** (Syntax / Lexical / Semantic error, Optimization demo), press **Analyze Stages**, then use the AST ▶ Play controls and the Optimization replay.
