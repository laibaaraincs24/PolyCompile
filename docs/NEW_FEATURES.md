# New in this version — stage-stop errors, AST replay, optimization lab

## 1. The compiler stops exactly where the error is
`POST /compile` now always answers with a structured result (`status: "success" | "error"`).
When a stage fails (`compiler/analysis.py`):

| Part | What you see |
|---|---|
| Stage strip / pipeline | ✓ stages that ran, ✖ the failing stage (red), ⏸ later stages "Not executed" |
| Error banner | error kind (Lexical / Syntax / Semantic), stage, line + column, source snippet with `^` caret, fix hint ("Did you mean `count`?") |
| Editor | the faulty line is highlighted and its line number turns red; **Go to line** button |
| Result cards | cards of skipped stages are greyed out with the reason |

Error kinds: **lexical** (unterminated string, bad indentation), **syntax** (missing `;`, `)`, `:`),
**semantic** (undeclared / undefined name). For Python an identifier that is defined nowhere in the
program is reported as a semantic error (`NameError` in advance).

## 2. Step-by-step AST
The AST card has Play / Pause / Back / Next / Restart / End, speed control and a slider.
Nodes appear in the order the parser creates them, the source pane shows which line is being parsed,
and a sentence explains every step. On a **syntax error the tree stops growing**: the last node is a red
error node and every line after the error is struck out ("never parsed").
* Python: tree built from the longest valid prefix of the program.
* C / C++ (built-in parser): the real half-built tree, including the blocks that were still open.
* JavaScript: TypeScript's error-tolerant parser, cut at the error position.
* Java: token outline (a JDK parser is only used when the code is valid).

## 3. Optimization lab (Python, C, C++)
* "Code lines before / after", lines removed, lines simplified, which line numbers survive.
* Side-by-side **Before (your code)** and **After (what is left)** panes. Removed lines are struck through
  with the reason (dead code, unreachable, constant branch…), simplified lines show what changed.
* **Replay optimization**: the optimizer's steps (`5. Constant folding · line 6: 2 * 3 → 6`) can be played, paused, stepped
  and clicked in the step list.
* Instruction-by-instruction diff of the intermediate code (TAC).

How it works: C/C++ TAC lines remember their source line (`Lowerer.lines`, `optimizer.Ins`), Python statements
are matched between the original and optimized AST (`compiler/optimization/source_view.py`).
The Python optimizer now also folds constant `if`/`while` conditions and removes unreachable code,
and no longer mutates the caller's tree.

## 4. Extras
* "Optimization demo / Syntax / Lexical / Semantic error demo" sample selector next to **Load Example**.
* Fixed the editor auto-indent on Enter (it never triggered because of an escaping bug).
* Java and JavaScript optimization is *not* simulated: the source view is shown only where a real optimizer exists.

Tests: `python -m unittest discover -s tests` (`tests/test_analysis.py` covers the new behaviour).
