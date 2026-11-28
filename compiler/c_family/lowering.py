"""Stage 4 - lower the checked AST to three-address code, including loop control flow."""
import re
from .errors import Unsupported
from .tac import fmt  # noqa: F401

OPNAME = {"+": "ADD", "-": "SUB", "*": "MULT", "/": "DIV", "%": "MOD", "<": "LT", ">": "GT",
          "<=": "LTE", ">=": "GTE", "==": "EQ", "!=": "NOTEQ"}


def char_atom(node):
    """Readable character constant; unprintable characters fall back to their numeric code."""
    simple = {"\\n": "\\n", "\\t": "\\t", "\\r": "\\r", "\\0": "\\0", "\\\\": "\\\\", "\\'": "\\'"}
    if node.raw in simple: return f"'{simple[node.raw]}'"
    ch = chr(node.value)
    return f"'{ch}'" if ch.isprintable() and ch not in "'\\" else str(node.value)


def num_atom(v):
    if isinstance(v, float):
        r = repr(v)
        return r if ("." in r or "e" in r) else r + ".0"
    return str(v)


class Lowerer:
    def __init__(self):
        self.out, self.temps, self.labels, self.loops = [], 0, 0, []
        self.lines, self.cur_line = [], None      # source line of every emitted TAC line (parallel to self.out)
        self.stats = {"for": 0, "while": 0, "do_while": 0}

    def temp(self): self.temps += 1; return f"t{self.temps}"
    def label(self): self.labels += 1; return f"L{self.labels}"
    def emit(self, s): self.out.append(s); self.lines.append(self.cur_line)
    def place(self, label): self.out.append(f"{label}:"); self.lines.append(self.cur_line)

    # ---- program / functions ----------------------------------------------
    def program(self, root):
        self.emit("MODULE_BEGIN")
        for fn in root.kids:
            if fn.kind == "FunctionDecl": self.function(fn)
        self.emit("MODULE_END")
        return self.out

    def function(self, fn):
        self.current = fn; self.cur_line = fn.line
        self.emit(f"FUNCTION_BEGIN {fn.name}({', '.join(s.uniq for s in fn.params_syms)})")
        for s in fn.body.kids: self.stmt(s)
        last = self.out[-1] if self.out else ""
        if not last.startswith("RETURN"):
            self.cur_line = getattr(fn.body, "end_line", None) or self.cur_line
            self.emit("RETURN" if fn.type == "void" else "RETURN 0")
        self.emit(f"FUNCTION_END {fn.name}")

    # ---- statements --------------------------------------------------------
    def stmt(self, n):
        k = n.kind
        if k != "CompoundStmt" and getattr(n, "line", None): self.cur_line = n.line
        if k == "CompoundStmt":
            for s in n.kids: self.stmt(s)
        elif k == "DeclStmt":
            for d in n.kids: self.var_decl(d)
        elif k == "ExprStmt": self.effect(n.expr)
        elif k == "NullStmt": pass
        elif k == "IfStmt":
            other = self.label(); end = self.label() if n.other else other
            self.jump_if(n.cond, False, other)
            self.stmt(n.then)
            if n.other:
                self.cur_line = n.line
                self.emit(f"GOTO {end}"); self.place(other); self.stmt(n.other)
            self.place(end)
        elif k == "WhileStmt":
            self.stats["while"] += 1
            top, end = self.label(), self.label()
            self.place(top); self.jump_if(n.cond, False, end)
            self.loops.append((top, end)); self.stmt(n.body); self.loops.pop()
            self.cur_line = n.line
            self.emit(f"GOTO {top}"); self.place(end)
        elif k == "DoStmt":
            self.stats["do_while"] += 1
            top, cont, end = self.label(), self.label(), self.label()
            self.place(top)
            self.loops.append((cont, end)); self.stmt(n.body); self.loops.pop()
            self.cur_line = n.cond.line or n.line
            self.place(cont); self.jump_if(n.cond, True, top); self.place(end)
        elif k == "ForStmt":
            self.stats["for"] += 1
            top, step, end = self.label(), self.label(), self.label()
            if n.init is not None: self.stmt(n.init)
            self.place(top)
            if n.cond is not None: self.jump_if(n.cond, False, end)
            self.loops.append((step, end)); self.stmt(n.body); self.loops.pop()
            self.cur_line = n.line
            self.place(step)
            for s in n.steps: self.effect(s)
            self.emit(f"GOTO {top}"); self.place(end)
        elif k == "BreakStmt": self.emit(f"GOTO {self.loops[-1][1]}")
        elif k == "ContinueStmt": self.emit(f"GOTO {self.loops[-1][0]}")
        elif k == "ReturnStmt":
            if n.value is None: self.emit("RETURN")
            else: self.emit(f"RETURN {self.coerce(self.value(n.value), n.value.type, self.current.type)}")
        elif k == "CoutStmt": self.cout(n)
        else: raise Unsupported(f"lowering {k}")

    def var_decl(self, d):
        sym = d.sym
        if d.is_array:
            self.emit(f"ARRAY {sym.uniq}[{d.array_size}]")
            items = d.init.items if d.init is not None else []
            for i in range(d.array_size if items else 0):
                v = self.coerce(self.value(items[i]), items[i].type, d.type) if i < len(items) else "0"
                self.emit(f"{sym.uniq}[{i}] = {v}")
        elif d.init is not None:
            self.assign_cast(sym.uniq, self.value(d.init), d.init.type, d.type)

    # ---- helpers -------------------------------------------------------------
    def assign_cast(self, dest, v, src, dst):
        if dst == "double" and src != "double": self.emit(f"{dest} = CAST_DOUBLE {v}")
        elif dst in ("int", "char") and src == "double": self.emit(f"{dest} = CAST_INT {v}")
        elif dst == "bool" and src != "bool": self.emit(f"{dest} = CAST_BOOL {v}")
        else: self.emit(f"{dest} = {v}")

    def coerce(self, v, src, dst):
        if (dst == "double" and src != "double") or (dst in ("int", "char") and src == "double") or (dst == "bool" and src not in ("bool",)):
            t = self.temp(); self.assign_cast(t, v, src, dst); return t
        return v

    def jump_if(self, e, sense, target):
        """Emit code that jumps to ``target`` when ``e`` evaluates to ``sense`` (short-circuit aware)."""
        if e.kind == "BinaryOperator" and not e.is_assign and e.op in ("&&", "||"):
            is_and = e.op == "&&"
            if is_and == (not sense):          # (a && b) false-jump  /  (a || b) true-jump: either side decides
                self.jump_if(e.left, sense, target); self.jump_if(e.right, sense, target)
            else:
                skip = self.label()
                self.jump_if(e.left, not sense, skip); self.jump_if(e.right, sense, target); self.place(skip)
            return
        if e.kind == "UnaryOperator" and e.op == "!" and not getattr(e, "incdec", False):
            self.jump_if(e.operand, not sense, target); return
        self.emit(f"IF_{'TRUE' if sense else 'FALSE'} {self.value(e)} GOTO {target}")

    # ---- expressions ---------------------------------------------------------
    def effect(self, e):
        """Evaluate for side effects only (statement context)."""
        if e.kind == "UnaryOperator" and getattr(e, "incdec", False):
            self.incdec(e, need_value=False)
        elif e.kind == "CallExpr" and e.name in ("printf", "puts", "putchar"):
            self.stdio(e)
        elif e.kind == "CallExpr":
            self.call(e, want=False)
        else:
            self.value(e)

    def value(self, e):
        k = e.kind
        if k == "IntegerLiteral": return str(e.value)
        if k == "FloatingLiteral": return num_atom(e.value)
        if k == "CXXBoolLiteralExpr": return str(e.value)
        if k == "CharacterLiteral": return char_atom(e)
        if k == "StringLiteral": return '"' + e.text + '"'
        if k == "DeclRefExpr": return e.sym.uniq
        if k == "ArraySubscriptExpr":
            idx = self.value(e.index); t = self.temp(); self.emit(f"{t} = {e.sym.uniq}[{idx}]"); return t
        if k == "CallExpr": return self.call(e, want=True)
        if k == "CStyleCastExpr":
            v = self.value(e.operand); src, dst = e.operand.type, e.type
            if dst == "double" and src != "double": op = "CAST_DOUBLE"
            elif dst in ("int", "char") and src == "double": op = "CAST_INT"
            elif dst == "bool" and src != "bool": op = "CAST_BOOL"
            else: return v
            t = self.temp(); self.emit(f"{t} = {op} {v}"); return t
        if k == "UnaryOperator":
            if getattr(e, "incdec", False): return self.incdec(e, need_value=True)
            v = self.value(e.operand)
            if e.op == "+": return v
            t = self.temp(); self.emit(f"{t} = {'NEG' if e.op == '-' else 'NOT'} {v}"); return t
        if k == "BinaryOperator":
            if e.is_assign: return self.assign(e)
            if e.op in ("&&", "||"): return self.logical_value(e)
            a = self.value(e.left); b = self.value(e.right); t = self.temp()
            op = OPNAME[e.op]
            if op == "DIV" and e.type == "int": op = "IDIV"
            self.emit(f"{t} = {a} {op} {b}"); return t
        raise Unsupported(f"lowering {k}")

    def logical_value(self, e):
        t, done, other = self.temp(), self.label(), self.label()
        is_and = e.op == "&&"
        self.jump_if(e.left, not is_and, other)      # && : left false decides 0 ; || : left true decides 1
        self.jump_if(e.right, not is_and, other)
        self.emit(f"{t} = {1 if is_and else 0}"); self.emit(f"GOTO {done}")
        self.place(other); self.emit(f"{t} = {0 if is_and else 1}"); self.place(done)
        return t

    def lvalue(self, target):
        """Return (kind, name, index_atom) for an assignable expression."""
        if target.kind == "DeclRefExpr": return ("var", target.sym.uniq, None)
        return ("elem", target.sym.uniq, self.value(target.index))

    def assign(self, e):
        kind, name, idx = self.lvalue(e.left)
        lt, rt = e.left.type, e.right.type
        if e.op == "=":
            v = self.value(e.right)
            if kind == "var": self.assign_cast(name, v, rt, lt); return name
            v = self.coerce(v, rt, lt); self.emit(f"{name}[{idx}] = {v}"); return v
        r = self.value(e.right)
        op = OPNAME[e.op[0]]
        rtype = "double" if "double" in (lt, rt) else "int"
        if op == "DIV" and rtype == "int": op = "IDIV"
        cur = name if kind == "var" else self.temp()
        if kind == "elem": self.emit(f"{cur} = {name}[{idx}]")
        if rtype == "double" and lt != "double":
            t = self.temp(); self.emit(f"{t} = {cur} {op} {r}")
            res = self.temp() if kind == "elem" else name; self.emit(f"{res} = CAST_INT {t}")
        elif kind == "var":
            self.emit(f"{name} = {name} {op} {r}"); return name
        else:
            res = self.temp(); self.emit(f"{res} = {cur} {op} {r}")
        if kind == "elem": self.emit(f"{name}[{idx}] = {res}")
        return res

    def incdec(self, e, need_value):
        kind, name, idx = self.lvalue(e.operand)
        op = "ADD" if e.op == "++" else "SUB"
        if kind == "var":
            old = None
            if need_value and not e.prefix:
                old = self.temp(); self.emit(f"{old} = {name}")
            self.emit(f"{name} = {name} {op} 1")
            return old if old else name
        cur = self.temp(); new = self.temp()
        self.emit(f"{cur} = {name}[{idx}]"); self.emit(f"{new} = {cur} {op} 1"); self.emit(f"{name}[{idx}] = {new}")
        return cur if (need_value and not e.prefix) else new

    def call(self, e, want):
        args = [self.coerce(self.value(a), a.type, p) for a, p in zip(e.args, e.info.params)]
        if e.info.ret == "void" or not want:
            self.emit(f"CALL {e.name}({', '.join(args)})"); return ""
        t = self.temp(); self.emit(f"{t} = CALL {e.name}({', '.join(args)})"); return t

    def stdio(self, e):
        if e.name == "putchar":
            self.emit(f"PRINTF \"%c\", {self.value(e.args[0])}"); return
        if e.name == "puts":
            self.emit(f'PRINTF "{e.args[0].text}\\n"'); return
        args = [self.value(a) for a in e.args[1:]]
        self.emit("PRINTF " + ", ".join([self.value(e.args[0]), *args]))

    def cout(self, n):
        for it in n.items:
            if getattr(it, "is_endl", False): self.emit("COUT_ENDL")
            elif it.kind == "StringLiteral": self.emit(f'COUT_STR "{it.text}"')
            else:
                v = self.value(it)
                self.emit(f"{'COUT_CHAR' if it.type == 'char' else 'COUT'} {v}")
