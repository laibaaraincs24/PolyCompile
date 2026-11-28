"""CPython-backed Python frontend: tokenize + ast.parse + compile validation."""
import ast
import io
import tokenize as py_tokenize


def _convert_tokens(raw):
    tokens = []
    for item in raw:
        if item.type in (py_tokenize.ENCODING, py_tokenize.ENDMARKER, py_tokenize.NL, py_tokenize.NEWLINE, py_tokenize.INDENT, py_tokenize.DEDENT):
            continue
        if item.type == py_tokenize.COMMENT:
            kind = "COMMENT"
        elif item.type == py_tokenize.NAME:
            kind = "KEYWORD" if item.string in __import__("keyword").kwlist else "IDENTIFIER"
        elif item.type == py_tokenize.NUMBER:
            kind = "NUMBER"
        elif item.type == py_tokenize.STRING:
            kind = "STRING"
        elif item.type == py_tokenize.OP:
            kind = "OPERATOR" if item.string in "+-*/%=<>!&|^~:@" else "SYMBOL"
        else:
            kind = py_tokenize.tok_name.get(item.type, "TOKEN")
        tokens.append({"type": kind, "value": item.string, "line": item.start[0], "column": item.start[1] + 1})
    return tokens


def tokenize_python_tolerant(source: str):
    """Tokens recognised before any lexical error (used to show how far the lexer got)."""
    raw = []
    try:
        for item in py_tokenize.generate_tokens(io.StringIO(source).readline): raw.append(item)
    except (IndentationError, SyntaxError, py_tokenize.TokenError):
        pass
    return _convert_tokens(raw)


def analyze_python(source: str):
    try:
        raw = list(py_tokenize.generate_tokens(io.StringIO(source).readline))
    except (IndentationError, SyntaxError, py_tokenize.TokenError) as exc:
        line = getattr(exc, "lineno", None) or (exc.args[1][0] if len(exc.args) > 1 and isinstance(exc.args[1], tuple) else "?")
        col = getattr(exc, "offset", None) or (exc.args[1][1] if len(exc.args) > 1 and isinstance(exc.args[1], tuple) else "?")
        raise SyntaxError(f"Python lexical error: {exc} at line {line}, column {col}") from exc
    tokens = _convert_tokens(raw)
    try:
        tree = ast.parse(source, filename="<editor>", mode="exec", type_comments=True)
        compile(tree, "<editor>", "exec")
    except SyntaxError as exc:
        raise SyntaxError(f"Python syntax error: {exc.msg} at line {exc.lineno or '?'}, column {exc.offset or '?'}") from exc
    return tokens, tree
