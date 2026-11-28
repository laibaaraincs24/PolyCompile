# Architecture and analysis boundaries

## Frontend dispatch

`compiler/pipeline.py` dispatches through `compiler/frontends/FRONTENDS`:

- Python uses CPython `tokenize`, `ast.parse`, and `compile`.
- C/C++ first go through the built-in subset compiler (`compiler/c_family/`: `lexer.py` → `parser.py` → `semantic.py` → `lowering.py` → `optimizer.py` → `target.py`, with `vm.py` to execute the TAC). It raises `Unsupported` for constructs outside the subset, and the pipeline then falls back to the native route below. A syntax error in the subset is cross-checked with GCC/Clang before being reported.
- C/C++ outside the subset: syntax is checked with GCC/Clang; Clang's JSON AST dump supplies a source-filtered structured tree.
- Java syntax is checked with `javac`; `JavaAstDump.java` uses the JDK `com.sun.source.tree` API and `Trees` source positions to serialize the actual compiler tree.
- JavaScript syntax is checked with `node --check`; the TypeScript compiler API supplies a structured JavaScript AST.

The shared native scanner reports token kind, lexeme, line and column. Native compiler ASTs retain compiler-specific node names. Large ASTs are bounded before they reach the browser.

## Six stages and truthful status

1. **Lexical Analysis** — language-aware token categories and source positions.
2. **Syntax Analysis** — CPython AST, Clang AST, JDK compiler AST, or TypeScript AST.
3. **Semantic Analysis** — Python runs a conservative AST name/scope pass and reports possible unresolved names. C/C++ semantic diagnostics come from GCC/Clang, Java from javac, and JavaScript from TypeScript's checker when installed (Node syntax validation remains the baseline). This is not a unified cross-language type system.
4. **Intermediate Code** — Python common statements are lowered to readable educational three-address-style instructions. Native language ASTs currently produce structural educational IR, not executable cross-language TAC.
5. **Optimization** — Python uses a conservative AST pass for constant folding, straight-line constant propagation, and unused pure local assignment removal inside functions. The report gives per-pass counts and before/after instruction totals. Other languages are marked Partial because their current IR is structural, not executable TAC.
6. **Target Code** — Python emits educational stack-machine instructions; C/C++ emit real compiler assembly; Java emits JVM bytecode disassembly; JavaScript emits V8 bytecode diagnostics. Python's VM code is educational, not native CPU machine code.

The frontend UI displays `Partial` where a complete pass is not implemented. C/C++/JavaScript optimization remains Partial because their intermediate representation is structural rather than executable TAC. Syntax validation success must not be interpreted as complete compilation.

## AST visualization

The tree UI uses a source-aware node model with line/column details, expandable branches, expand/collapse controls, a selected-node inspector and a node cap for large programs. The raw AST JSON remains available in a collapsed technical-details section; token and symbol tables are compact, and raw IR listings are collapsed by default.

## Execution

`compiler/runtime.py` selects installed runtimes/compilers, writes source to temporary directories, invokes argument arrays with `shell=False`, passes stdin, applies timeouts and bounded file-backed output, and cleans temporary files. These controls are operational safeguards, not a secure sandbox. Production multi-user execution requires isolated containers or VMs, privilege separation, resource quotas, network restrictions and process-tree cleanup.

## C/C++ subset compiler and loops

`compiler/c_family/tac.py` defines the textual three-address code shared by every later stage (`IF_FALSE`, `IF_TRUE`, `GOTO`, labels, `PRINTF`, `COUT*`, `CALL`, array load/store). `lowering.py` turns `for`, `while` and `do-while` into labels and jumps (`continue`/`break` target the step/condition and end labels) and lowers `&&`/`||` with short-circuit jumps. `optimizer.py` is basic-block based: its constant table is cleared at every label, function boundary and unconditional jump, so a value assigned before a loop is never wrongly propagated into the loop body. `vm.py` executes the TAC; `tests/test_c_family.py` compares its output (optimized and unoptimized) with real GCC/G++ binaries.
