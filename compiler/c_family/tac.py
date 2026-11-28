"""Textual three-address code (TAC) shared by the lowering, optimizer, VM and target generator.

Instruction forms (one per line):
    L1:                      GOTO L1            IF_FALSE a GOTO L1     IF_TRUE a GOTO L1
    x = a                    x = a ADD b        x = NEG a              x = CAST_INT a
    x = arr[i]               arr[i] = a         ARRAY arr[10]
    x = CALL f(a, b)         CALL f(a)          RETURN [a]
    PRINTF "fmt", a, b       COUT a   COUT_CHAR a   COUT_STR "text"   COUT_ENDL
    FUNCTION_BEGIN f(p, q)   FUNCTION_END f     MODULE_BEGIN / MODULE_END
"""
import re

BIN_OPS = {"ADD", "SUB", "MULT", "DIV", "IDIV", "MOD", "LT", "GT", "LTE", "GTE", "EQ", "NOTEQ"}
UN_OPS = {"NEG", "NOT", "CAST_INT", "CAST_DOUBLE", "CAST_BOOL"}
ATOM = r"""(?:'(?:\\.|[^'\\])'|"(?:\\.|[^"\\])*"|-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|[A-Za-z_]\w*)"""
_NAME = r"[A-Za-z_]\w*"
_ATOM_RE = re.compile(ATOM)

_PATTERNS = [
    ("label",  re.compile(rf"^({_NAME}):$")),
    ("goto",   re.compile(rf"^GOTO ({_NAME})$")),
    ("if",     re.compile(rf"^IF_(FALSE|TRUE) ({ATOM}) GOTO ({_NAME})$")),
    ("ret",    re.compile(rf"^RETURN(?: ({ATOM}))?$")),
    ("array",  re.compile(rf"^ARRAY ({_NAME})\[(\d+)\]$")),
    ("fbegin", re.compile(rf"^FUNCTION_BEGIN ({_NAME})\((.*)\)$")),
    ("fend",   re.compile(rf"^FUNCTION_END ({_NAME})$")),
    ("call",   re.compile(rf"^(?:({_NAME}) = )?CALL ({_NAME})\((.*)\)$")),
    ("store",  re.compile(rf"^({_NAME})\[({ATOM})\] = ({ATOM})$")),
    ("load",   re.compile(rf"^({_NAME}) = ({_NAME})\[({ATOM})\]$")),
    ("un",     re.compile(rf"^({_NAME}) = ({'|'.join(sorted(UN_OPS))}) ({ATOM})$")),
    ("bin",    re.compile(rf"^({_NAME}) = ({ATOM}) ({'|'.join(sorted(BIN_OPS))}) ({ATOM})$")),
    ("copy",   re.compile(rf"^({_NAME}) = ({ATOM})$")),
]


def atoms_in(text):
    return [m.group() for m in _ATOM_RE.finditer(text)]


def parse(line):
    """Return a tuple whose first item is the instruction kind."""
    s = line.strip()
    for key in ("MODULE_BEGIN", "MODULE_END", "COUT_ENDL"):
        if s == key: return (key.lower(),)
    if s.startswith("PRINTF "):
        items = atoms_in(s[7:])
        return ("printf", items[0], items[1:])
    for prefix, kind in (("COUT_STR ", "cout_str"), ("COUT_CHAR ", "cout_char"), ("COUT ", "cout")):
        if s.startswith(prefix): return (kind, s[len(prefix):].strip())
    for kind, rx in _PATTERNS:
        m = rx.match(s)
        if m:
            g = m.groups()
            if kind == "fbegin": return (kind, g[0], [x.strip() for x in g[1].split(",") if x.strip()])
            if kind == "call": return (kind, g[0], g[1], atoms_in(g[2]))
            if kind == "if": return (kind, g[0] == "TRUE", g[1], g[2])
            return (kind, *g)
    raise ValueError(f"unrecognised TAC instruction: {line!r}")


def fmt(ins):
    k = ins[0]
    if k == "label": return f"{ins[1]}:"
    if k == "goto": return f"GOTO {ins[1]}"
    if k == "if": return f"IF_{'TRUE' if ins[1] else 'FALSE'} {ins[2]} GOTO {ins[3]}"
    if k == "ret": return "RETURN" + (f" {ins[1]}" if ins[1] is not None else "")
    if k == "array": return f"ARRAY {ins[1]}[{ins[2]}]"
    if k == "fbegin": return f"FUNCTION_BEGIN {ins[1]}({', '.join(ins[2])})"
    if k == "fend": return f"FUNCTION_END {ins[1]}"
    if k == "call": return (f"{ins[1]} = " if ins[1] else "") + f"CALL {ins[2]}({', '.join(ins[3])})"
    if k == "store": return f"{ins[1]}[{ins[2]}] = {ins[3]}"
    if k == "load": return f"{ins[1]} = {ins[2]}[{ins[3]}]"
    if k == "un": return f"{ins[1]} = {ins[2]} {ins[3]}"
    if k == "bin": return f"{ins[1]} = {ins[2]} {ins[3]} {ins[4]}"
    if k == "copy": return f"{ins[1]} = {ins[2]}"
    if k == "printf": return "PRINTF " + ", ".join([ins[1], *ins[2]])
    if k == "cout_str": return f"COUT_STR {ins[1]}"
    if k == "cout_char": return f"COUT_CHAR {ins[1]}"
    if k == "cout": return f"COUT {ins[1]}"
    if k == "cout_endl": return "COUT_ENDL"
    if k == "module_begin": return "MODULE_BEGIN"
    if k == "module_end": return "MODULE_END"
    raise ValueError(ins)


def is_number(a): return bool(re.fullmatch(r"-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", a))
def is_char(a): return len(a) >= 3 and a[0] == "'" and a[-1] == "'"
def is_string(a): return a.startswith('"')
def is_name(a): return bool(re.fullmatch(_NAME, a))
def is_temp(a): return bool(re.fullmatch(r"t\d+", a))


def uses(ins):
    """Names read by an instruction."""
    k = ins[0]
    cand = []
    if k == "if": cand = [ins[2]]
    elif k == "ret": cand = [ins[1]] if ins[1] else []
    elif k == "call": cand = ins[3]
    elif k == "store": cand = [ins[1], ins[2], ins[3]]
    elif k == "load": cand = [ins[2], ins[3]]
    elif k == "un": cand = [ins[3]]
    elif k == "bin": cand = [ins[2], ins[4]]
    elif k == "copy": cand = [ins[2]]
    elif k == "printf": cand = ins[2]
    elif k in ("cout", "cout_char"): cand = [ins[1]]
    return [a for a in cand if is_name(a)]


def defines(ins):
    k = ins[0]
    if k in ("un", "copy", "load", "bin"): return ins[1]
    if k == "call": return ins[1]
    return None
