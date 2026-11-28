"""Stage-aware analysis: run every compiler stage and, when one fails, stop *there*.

``analyze_code`` never raises for faulty user code. It returns a result dictionary with

* ``status``            - "success" or "error"
* ``stages``            - six entries; each is ``success`` / ``partial`` / ``error`` / ``skipped``
* ``error``             - which stage failed, the message, line/column, a source snippet and a hint
* ``ast_tree``          - the full AST on success, or the *partial* AST built before the error
                          (its last node is an error node) so the UI can grow the tree up to the problem.
"""
import ast
import builtins
import difflib
import re
import time

from compiler.c_family import compile_c_family, Unsupported
from compiler.c_family.errors import SemanticError
from compiler.frontends.python_frontend import tokenize_python_tolerant
from compiler.pipeline import compile_code, _ast_json, _python_tree_view, _token_tree, LANGUAGES

STAGE_NAMES = ["Lexical Analysis", "Syntax Analysis", "Semantic Analysis",
               "Intermediate Code Generation", "Code Optimization", "Target Code Generation"]
STAGE_KIND = ["Lexical error", "Syntax error", "Semantic error"]
STAGE_DESC = [
    "The source text is split into tokens.",
    "The tokens are arranged into a syntax tree (AST).",
    "Names, scopes and types are checked.",
    "The tree is flattened into three-address code.",
    "Redundant work is removed from the intermediate code.",
    "Target instructions are generated.",
]

_LOC_PATTERNS = [
    re.compile(r"at line (\d+)(?:, column (\d+))?"),
    re.compile(r"<source>[^\s:]*:(\d+)(?::(\d+))?"),
    re.compile(r"\.(?:java|js|c|cpp):(\d+)(?::(\d+))?"),
    re.compile(r"line (\d+)"),
]

_LEXICAL_WORDS = ("unterminated", "missing terminating", "stray", "unclosed string", "illegal character",
                  "unclosed comment", "invalid or unexpected token", "invalid suffix", "invalid digit",
                  "unknown escape", "unexpected eof while parsing", "eol while scanning")
_SEMANTIC_WORDS = ("undeclared", "undefined reference", "incompatible", "conflicting types", "redefinition",
                   "too many arguments", "too few arguments", "implicit declaration", "invalid operands",
                   "has no member", "not declared", "no matching", "cannot convert", "cannot find symbol",
                   "might not have been initialized", "missing return statement", "unreachable statement",
                   "is already defined", "cannot be applied", "non-static", "unreported exception",
                   "was not declared", "invalid conversion", "lvalue required", "assignment of read-only",
                   "redeclared", "unknown type name", "does not name a type")


# ------------------------------------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------------------------------------
def parse_location(message):
    for rx in _LOC_PATTERNS:
        m = rx.search(message or "")
        if m:
            line = int(m.group(1)); col = int(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else None
            return line, col
    return None, None


def clean_message(language, raw):
    """Short human readable message extracted from the full compiler output."""
    raw = (raw or "").strip()
    m = re.search(r"error:\s*(.+)", raw)                       # gcc / clang / javac
    if m: return m.group(1).strip()
    m = re.search(r"SyntaxError:\s*(.+)", raw)                 # node
    if m: return m.group(1).strip()
    m = re.match(r"(?:Python (?:syntax|lexical) error|C\+\+ (?:syntax|semantic) error|C (?:syntax|semantic) error)"
                 r"(?: at line \d+(?:, column \d+)?)?:\s*(.+)", raw, re.S)
    if m:
        text = m.group(1)
        text = re.sub(r"\s+at line \d+(?:, column \d+)?\s*$", "", text).strip()
        return text
    return raw.splitlines()[0] if raw else "Unknown error"


def classify_stage(language, exc, message):
    low = message.lower()
    if isinstance(exc, SemanticError): return 2
    if language == "python":
        return 0 if message.startswith("Python lexical error") else 1
    if any(w in low for w in _SEMANTIC_WORDS): return 2
    if any(w in low for w in _LEXICAL_WORDS): return 0
    return 1


def make_snippet(source, line, col, context=2):
    lines = source.splitlines() or [""]
    if not line: return None
    line = max(1, min(line, len(lines)))
    lo, hi = max(1, line - context), min(len(lines), line + 1)
    return {"lines": [{"no": n, "text": lines[n - 1], "error": n == line} for n in range(lo, hi + 1)],
            "line": line, "column": col}


def _identifiers(source):
    return set(re.findall(r"[A-Za-z_]\w*", source))


def build_hint(language, stage, message, source, line, col):
    low = message.lower()
    # --- did you mean ...? -----------------------------------------------------------------
    m = re.search(r"'([A-Za-z_]\w*)'", message) or re.search(r"symbol:\s+variable\s+(\w+)", message)
    if stage == 2 and m:
        name = m.group(1)
        pool = {w for w in _identifiers(source) if w != name and len(w) > 1}
        pool -= {"int", "char", "float", "double", "void", "return", "include", "stdio", "printf", "iostream", "cout", "endl"}
        close = difflib.get_close_matches(name, sorted(pool), n=1, cutoff=0.6)
        if close:
            return f"'{name}' is not defined here. Did you mean '{close[0]}'? Otherwise declare '{name}' before using it."
        return f"'{name}' is used but never declared/defined. Declare it before this line (check spelling and scope)."
    if "expected ';'" in low or "';' expected" in low:
        return "A statement is missing its ending semicolon ( ; ). Add it at the end of the previous statement."
    if "expected ':'" in low:
        return "if / elif / else / for / while / def / class lines must end with a colon ( : )."
    if "was never closed" in low or "expected ')'" in low or "')' expected" in low:
        return "A bracket is not closed. Make sure every ( has a matching ) — and every [ ] and { } too."
    if "expected '}'" in low or "reached end of file" in low or "end of file" in low:
        return "A block is not closed: add the missing } (or check for an extra {)."
    if "indent" in low:
        return "Indentation problem: lines inside the same block must use exactly the same indentation."
    if "unterminated string" in low or "missing terminating" in low or "unclosed string" in low:
        return "A string literal is missing its closing quote."
    if "perhaps you forgot a comma" in low:
        return "Two values are next to each other. Put a comma between them, or add the missing operator."
    if "invalid syntax" in low or "unexpected token" in low or "expected expression" in low:
        return "The tokens before this point do not form a valid statement. Check the previous token and this one."
    if "main" in low and "undefined" in low:
        return "Every C/C++ program needs a main() function as its entry point."
    return None


def error_node(kind_text, message, line, col):
    return {"name": "✖ " + kind_text, "kind": "error", "detail": message, "line": line, "column": col, "children": []}


# ------------------------------------------------------------------------------------------------
# partial trees
# ------------------------------------------------------------------------------------------------
def _drop_after(node, cut):
    if isinstance(node, dict):
        if isinstance(node.get("line"), int) and node["line"] > cut and node.get("node_type") != "Module":
            return None
        for key, value in list(node.items()):
            if isinstance(value, dict):
                r = _drop_after(value, cut)
                if r is None: node.pop(key)
            elif isinstance(value, list):
                node[key] = [x for x in (_drop_after(i, cut) if isinstance(i, dict) else i for i in value) if x is not None]
    return node


def python_partial_tree(source, err_line):
    """Parse the longest prefix of the program that is still valid Python."""
    lines = source.splitlines()
    top = min(len(lines), (err_line or len(lines) + 1) - 1)
    for cut in range(top, -1, -1):
        prefix = "\n".join(lines[:cut])
        tail = next((l for l in reversed(lines[:cut]) if l.strip()), "")
        indent = tail[:len(tail) - len(tail.lstrip())]
        attempts = [prefix]
        if tail.rstrip().endswith(":"): attempts.append(prefix + "\n" + indent + "    pass")
        for text in attempts:
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            data = _drop_after(_ast_json(tree), cut)
            return _python_tree_view(data), cut
    return _python_tree_view({"node_type": "Module", "body": []}), 0


def _attach_python_error(view, source, err_line, err):
    """Attach the error node to the deepest block that is still open at the error line."""
    cur = view
    text = source.splitlines()[err_line - 1] if err_line and err_line <= len(source.splitlines()) else ""
    ind = len(text) - len(text.lstrip())
    while True:
        kids = cur.get("children", [])
        last = kids[-1] if kids else None
        if not last or not (last.get("column") and last["column"] <= ind): break
        groups = [k for k in last.get("children", []) if k.get("kind") == "group"]
        if not groups:
            if re.match(r"(FunctionDef|AsyncFunctionDef|ClassDef|If|For|While|With|Try)", last.get("name", "")):
                groups = [{"name": "Body", "kind": "group", "children": []}]      # block opened but nothing parsed inside yet
                last.setdefault("children", []).append(groups[0])
            else:
                break
        cur = groups[-1]
    cur.setdefault("children", []).append(err)


def prune_tree(tree, err_line, err_col):
    """Keep only nodes that start before the error position (for tolerant native ASTs). Returns open node."""
    def before(n):
        ln, cl = n.get("line"), n.get("column") or 0
        return ln is None or ln < err_line or (ln == err_line and cl < (err_col or 10 ** 9))
    open_node = tree
    def walk(n):
        nonlocal open_node
        kids = [k for k in n.get("children", []) if before(k)]
        n["children"] = kids
        open_node = n
        if kids: walk(kids[-1])
    walk(tree)
    return open_node


_BLOCK_OPEN = {"{": "}", "(": ")", "[": "]"}


def outline_from_tokens(tokens, err_line, err_col):
    """Fallback partial tree built from the tokens before the error: braces become nested blocks."""
    root = {"name": "Program (token outline)", "detail": "Recovered from tokens before the error — not a full parser AST.",
            "line": 1, "column": 1, "children": []}
    stack, cur, buf = [root], None, []

    def flush():
        nonlocal buf
        if not buf: return None
        text = " ".join(t["value"] for t in buf)
        first = buf[0]
        node = {"name": "Statement: " + (text if len(text) < 38 else text[:37] + "…"), "detail": text,
                "line": first["line"], "column": first["column"], "children": []}
        stack[-1]["children"].append(node); buf = []
        return node

    for t in tokens:
        if t["type"] == "COMMENT": continue
        if err_line and (t["line"] > err_line or (t["line"] == err_line and (err_col or 0) and t["column"] >= err_col)): break
        v = t["value"]
        if t["type"] in ("STRING",) or t["type"] == "PREPROCESSOR":
            buf.append(t)
            if t["type"] == "PREPROCESSOR": flush()
        elif v == "{":
            node = flush() or {"name": "Block", "detail": "{ ... }", "line": t["line"], "column": t["column"], "children": []}
            if node not in stack[-1]["children"]: stack[-1]["children"].append(node)
            stack.append(node)
        elif v == "}":
            flush()
            if len(stack) > 1: stack.pop()
        elif v == ";":
            buf.append(t); flush()
        else:
            buf.append(t)
    flush()
    return root, stack[-1]


# ------------------------------------------------------------------------------------------------
# Python: undefined names are a hard semantic error
# ------------------------------------------------------------------------------------------------
def find_undefined_names(tree):
    """Names that are read but defined *nowhere* in the program (and are not builtins) -> NameError."""
    defined = set(dir(builtins)) | {"__name__", "__file__", "__doc__", "__package__", "__spec__", "__loader__", "__builtins__"}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)): defined.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): defined.add(n.name)
        elif isinstance(n, ast.arg): defined.add(n.arg)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if a.name == "*": return []                      # star import: cannot know the names
                defined.add((a.asname or a.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name: defined.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)): defined.update(n.names)
        elif isinstance(n, getattr(ast, "MatchAs", ())) and n.name: defined.add(n.name)
        elif isinstance(n, getattr(ast, "MatchStar", ())) and n.name: defined.add(n.name)
    missing = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in defined]
    missing.sort(key=lambda n: (n.lineno, n.col_offset))
    return missing


# ------------------------------------------------------------------------------------------------
# building the response
# ------------------------------------------------------------------------------------------------
def _stage(i, status, summary, output=None, description=None):
    return {"name": STAGE_NAMES[i], "status": status, "summary": summary,
            "description": description or STAGE_DESC[i], "output": output if output is not None else {}}


def _failure_stages(stage_idx, error, tokens, partial_view, full_ast_view, symbols, ok_stages=None):
    stages = []
    for i in range(6):
        if i < stage_idx:
            if ok_stages and i in ok_stages: stages.append(ok_stages[i]); continue
            if i == 0:
                stages.append(_stage(0, "success", f"{len(tokens)} tokens recognized.", {"tokens": tokens, "token_tree": _token_tree(tokens)}))
            elif i == 1:
                stages.append(_stage(1, "success", "Syntax accepted — the full AST was built.", {"tree": full_ast_view, "ast": None}))
            else:
                stages.append(_stage(i, "success", "Completed.", {}))
        elif i == stage_idx:
            out = {"error": error}
            if i == 0: out.update(tokens=tokens, token_tree=_token_tree(tokens))
            if i == 1: out.update(tree=partial_view, partial=True, tokens=tokens)
            if i == 2: out.update(report={"symbols": symbols or {}, "issues": [{"severity": "error", "message": error["message"], "line": error["line"]}], "checks": [], "checked": 0},
                                  tree=full_ast_view)
            where = f" at line {error['line']}" if error.get("line") else ""
            stages.append(_stage(i, "error", f"{error['kind']}{where}: {error['message']}", out))
        else:
            stages.append(_stage(i, "skipped", f"Not executed — compilation stopped at stage {stage_idx + 1} ({STAGE_NAMES[stage_idx]}).", {}))
    return stages


def _base_result(language, source, status, stages, tokens, tree, error=None, partial=False, extra=None):
    res = {"status": status, "language": language, "failed_stage": error["stage_index"] if error else None,
           "error": error, "stages": stages, "tokens": tokens, "ast_tree": tree, "ast_partial": partial,
           "lexical_tree": _token_tree(tokens), "tac": [], "optimized_tac": [], "symbol_table": {},
           "optimization_report": {}, "target_code": [], "cross_language": None, "source_view": None, "ir_diff": None,
           "source_lines": source.splitlines(),
           "summary": {"token_count": len(tokens), "statement_count": 0, "symbol_count": 0, "tac_count": 0,
                       "optimized_count": 0, "target_instruction_count": 0}}
    if extra: res.update(extra)
    return res


def _make_error(language, source, stage_idx, raw, line=None, col=None, kind=None):
    if line is None: line, col = parse_location(raw)
    if col is None and language in ("javascript", "java"):          # node / javac print a caret line under the source line
        m = re.search(r"\n( *)\^+[ \t]*(?:\n|$)", raw)
        if m: col = len(m.group(1)) + 1
    message = clean_message(language, raw)
    return {"stage_index": stage_idx, "stage_name": STAGE_NAMES[stage_idx], "kind": kind or STAGE_KIND[min(stage_idx, 2)],
            "message": message, "raw": raw, "line": line, "column": col,
            "snippet": make_snippet(source, line, col), "hint": build_hint(language, stage_idx, message, source, line, col)}


_PY_LEXICAL = ("unterminated string", "unterminated triple", "invalid character", "invalid non-printable", "invalid decimal literal",
               "invalid hexadecimal", "invalid octal", "invalid binary", "unexpected character after line continuation",
               "unexpected indent", "unindent does not match", "inconsistent use of tabs", "leading zeros", "unmatched ')'",
               "unmatched ']'", "unmatched '}'", "invalid imaginary", "unexpected eof")


def _python_failure(source, exc, message):
    # CPython's own parser gives the most precise message and position, so ask it first.
    try:
        ast.parse(source, type_comments=True)
        msg, line, col = clean_message("python", message), *parse_location(message)
    except SyntaxError as e:
        msg, line, col = e.msg, e.lineno, e.offset
    stage = 0 if any(w in msg.lower() for w in _PY_LEXICAL) else 1
    error = _make_error("python", source, stage, f"Python syntax error: {msg} at line {line}, column {col}", line, col)
    error["message"] = msg
    tokens = tokenize_python_tolerant(source)
    view, cut = python_partial_tree(source, error["line"])
    _attach_python_error(view, source, error["line"], error_node(error["kind"], error["message"], error["line"], error["column"]))
    stages = _failure_stages(stage, error, tokens, view, None, None)
    return _base_result("python", source, "error", stages, tokens, view, error, True, {"ast_valid_until_line": cut})


def _c_family_failure(language, source, exc, message):
    progress = {}
    try:
        compile_c_family(source, language, progress)
    except Exception:                                   # noqa: BLE001 - we only want what was produced so far
        pass
    tokens = progress.get("tokens") or getattr(exc, "tokens", []) or []
    stage = classify_stage(language, exc, message)
    error = _make_error(language, source, stage, message)
    partial = progress.get("partial_ast")
    full = progress.get("ast")
    if stage == 1:
        if partial:
            tree = partial; open_node = progress.get("partial_open_node") or partial
        else:
            tree, open_node = outline_from_tokens(tokens, error["line"], error["column"])
        open_node.setdefault("children", []).append(error_node(error["kind"], error["message"], error["line"], error["column"]))
        stages = _failure_stages(stage, error, tokens, tree, None, None)
        return _base_result(language, source, "error", stages, tokens, tree, error, True)
    full_view = _tree_to_view(full) if full else None
    stages = _failure_stages(stage, error, tokens, None, full_view, progress.get("symbols"))
    return _base_result(language, source, "error", stages, tokens, full_view, error, False)


def _tree_to_view(node):
    return {"name": node.get("name"), "detail": node.get("detail"), "line": node.get("line"), "column": node.get("column"),
            "children": [_tree_to_view(c) for c in node.get("children", [])]}


def _native_failure(language, source, exc, message):
    tokens = getattr(exc, "tokens", []) or []
    stage = classify_stage(language, exc, message)
    error = _make_error(language, source, stage, message)
    tree = None; partial = False
    if stage == 1:
        tree = None
        if language == "javascript":
            tree = _tolerant_js_tree(source)
        if tree is not None:
            open_node = prune_tree(tree, error["line"] or 10 ** 9, error["column"])
        else:
            tree, open_node = outline_from_tokens(tokens, error["line"], error["column"])
        open_node.setdefault("children", []).append(error_node(error["kind"], error["message"], error["line"], error["column"]))
        partial = True
    stages = _failure_stages(stage, error, tokens, tree if stage == 1 else None, None, None)
    return _base_result(language, source, "error", stages, tokens, tree, error, partial)


def _tolerant_js_tree(source):
    """TypeScript's parser recovers from syntax errors, which gives a tree for the valid part."""
    try:
        from compiler.frontends.native_frontend import _javascript_ast
        return _javascript_ast(source, None)
    except Exception:                                    # noqa: BLE001
        return None


def _semantic_failure_from_success(result, source, bad_name, defined_hint_source):
    line, col = bad_name.lineno, bad_name.col_offset + 1
    raw = f"Python semantic error: name '{bad_name.id}' is not defined at line {line}, column {col}"
    error = _make_error("python", source, 2, raw, line, col)
    error["message"] = f"name '{bad_name.id}' is not defined"
    error["hint"] = build_hint("python", 2, f"'{bad_name.id}' undeclared", source, line, col)
    tokens, tree = result["tokens"], result["ast_tree"]
    ok = {0: result["stages"][0], 1: result["stages"][1]}
    stages = _failure_stages(2, error, tokens, None, tree, result.get("symbol_table"), ok)
    stages[2]["output"]["report"] = {**result["semantic_report"], "issues": [{"severity": "error", "message": error["message"], "line": line}] + result["semantic_report"].get("issues", [])}
    out = _base_result("python", source, "error", stages, tokens, tree, error, False,
                       {"symbol_table": result.get("symbol_table", {}), "semantic_report": result["semantic_report"],
                        "ast": result.get("ast")})
    out["summary"].update(statement_count=result["summary"]["statement_count"], symbol_count=result["summary"]["symbol_count"])
    return out


def analyze_code(source, language):
    """Run all stages; stop at the first failing stage and report it. Raises only for invalid requests."""
    language = (language or "").lower().strip()
    if language not in LANGUAGES: raise ValueError(f"Unsupported programming language: {language}")
    if not isinstance(source, str) or not source.strip(): raise ValueError("Please enter source code.")
    started = time.perf_counter()
    try:
        result = compile_code(source, language)
    except SemanticError as exc:
        res = _c_family_failure(language, source, exc, str(exc))
    except SyntaxError as exc:
        message = str(exc)
        res = (_python_failure(source, exc, message) if language == "python"
               else _c_family_failure(language, source, exc, message) if language in ("c", "cpp") and re.match(r"C(\+\+)? syntax error", message)
               else _native_failure(language, source, exc, message))
    except (RuntimeError, ValueError) as exc:
        message = str(exc)
        error = {"stage_index": 1, "stage_name": STAGE_NAMES[1], "kind": "Toolchain not available", "message": message, "raw": message,
                 "line": None, "column": None, "snippet": None,
                 "hint": "Install the language toolchain listed in README.md and make sure it is on PATH."}
        res = _base_result(language, source, "error", _failure_stages(1, error, [], None, None, None), [], None, error)
    else:
        result["status"] = "success"; result["error"] = None; result["failed_stage"] = None; result["ast_partial"] = False
        result["source_lines"] = source.splitlines()
        res = result
        if language == "python":
            try:
                missing = find_undefined_names(ast.parse(source))
            except SyntaxError:
                missing = []
            if missing:
                res = _semantic_failure_from_success(result, source, missing[0], source)
    res["compile_time_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return res
