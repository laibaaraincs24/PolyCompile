"""Stage 1 - lexical analysis for the C / C++ subset."""
import re
from .errors import Unsupported  # noqa: F401  (re-exported for convenience)

C_KEYWORDS = set("auto break case char const continue default do double else enum extern float for goto if inline int long register return short signed sizeof static struct switch typedef union unsigned void volatile while".split())
CPP_EXTRA = set("bool catch class delete false namespace new nullptr private protected public template this throw true try using virtual".split())

_TOKEN = re.compile(r'''
   (?P<ws>[ \t\r\f\v]+)
 | (?P<nl>\n)
 | (?P<lcomment>//[^\n]*)
 | (?P<bcomment>/\*.*?\*/)
 | (?P<pp>\#[^\n]*)
 | (?P<string>"(?:\\.|[^"\\\n])*")
 | (?P<char>'(?:\\.|[^'\\\n])+')
 | (?P<number>0[xX][0-9a-fA-F]+[uUlL]*|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?[fFlLuU]*)
 | (?P<ident>[A-Za-z_]\w*)
 | (?P<op>>>=|<<=|\+\+|--|\+=|-=|\*=|/=|%=|==|!=|<=|>=|&&|\|\||<<|>>|->|::|[-+*/%=<>!&|^~?:.,;(){}\[\]])
''', re.X | re.S)

_OPERATOR_CHARS = {"+", "-", "*", "/", "%", "=", "<", ">", "!", "&", "|", "^", "~", "?", ":"}


class Tok:
    __slots__ = ("kind", "value", "line", "col")

    def __init__(self, kind, value, line, col):
        self.kind, self.value, self.line, self.col = kind, value, line, col

    def as_dict(self):
        return {"type": self.kind, "value": self.value, "line": self.line, "column": self.col}


def tokenize(source: str, language: str):
    toks = []
    try:
        return _tokenize(source, language, toks)
    except SyntaxError as exc:
        exc.tokens = toks            # tokens recognised before the lexical error
        raise


def _tokenize(source: str, language: str, toks):
    label = "C" if language == "c" else "C++"
    keywords = C_KEYWORDS | (CPP_EXTRA if language == "cpp" else set())
    pos, line, col, n, line_start = 0, 1, 1, len(source), True
    while pos < n:
        if source.startswith("/*", pos) and "*/" not in source[pos + 2:]:
            raise SyntaxError(f"{label} syntax error at line {line}, column {col}: unterminated /* comment")
        m = _TOKEN.match(source, pos)
        if not m:
            ch = source[pos]
            if ch in "\"'":
                raise SyntaxError(f"{label} syntax error at line {line}, column {col}: missing terminating {ch} character")
            raise SyntaxError(f"{label} syntax error at line {line}, column {col}: stray {ch!r} in program")
        kind, text = m.lastgroup, m.group()
        if kind == "ws":
            col += len(text)
        elif kind == "nl":
            line += 1; col = 1; line_start = True
        elif kind in ("lcomment", "bcomment"):
            toks.append(Tok("COMMENT", text, line, col))
            nl = text.count("\n")
            if nl: line += nl; col = len(text.rsplit("\n", 1)[-1]) + 1
            else: col += len(text)
        else:
            if kind == "pp":
                if not line_start:
                    raise SyntaxError(f"{label} syntax error at line {line}, column {col}: stray '#' in program")
                if text.rstrip().endswith("\\"):
                    raise Unsupported("multi-line preprocessor directives")
                toks.append(Tok("PREPROCESSOR", text.rstrip(), line, col))
            elif kind == "string": toks.append(Tok("STRING", text, line, col))
            elif kind == "char": toks.append(Tok("CHARACTER", text, line, col))
            elif kind == "number": toks.append(Tok("NUMBER", text, line, col))
            elif kind == "ident": toks.append(Tok("KEYWORD" if text in keywords else "IDENTIFIER", text, line, col))
            else: toks.append(Tok("OPERATOR" if text in _OPERATOR_CHARS or len(text) > 1 and text not in ("::",) else "SYMBOL", text, line, col))
            line_start = False
            col += len(text)
        pos = m.end()
    return toks
