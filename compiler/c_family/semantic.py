"""Stage 3 - semantic analysis: scopes, names, types and C/C++ rules.

Annotates every expression node with ``.type`` ("int", "double", "char", "bool",
"string", "void") and every name with a ``Symbol``. Hard errors raise
``SemanticError``; softer problems are collected as warnings.
"""
import re
from .errors import SemanticError, Unsupported

NUMERIC = {"int", "double", "char", "bool"}
STDIO_HEADERS = {"stdio.h", "cstdio"}
MAX_ARRAY = 1_000_000


class Symbol:
    def __init__(self, name, uniq, type_, kind, line, scope, const=False, size=None, const_value=None):
        self.name, self.uniq, self.type, self.kind, self.line, self.scope = name, uniq, type_, kind, line, scope
        self.const, self.size, self.const_value = const, size, const_value


class FuncInfo:
    def __init__(self, name, ret, params, defined):
        self.name, self.ret, self.params, self.defined = name, ret, params, defined


def arith_type(a, b):
    return "double" if "double" in (a, b) else "int"


class Analyzer:
    def __init__(self, language):
        self.language = language
        self.label = "C++" if language == "cpp" else "C"
        self.includes, self.using_std = set(), False
        self.functions, self.issues, self.symbols = {}, [], {}
        self.scopes, self.loop_depth, self.current = [], 0, None
        self.used_names = {}
        self.loop_count = 0

    # ---- diagnostics -----------------------------------------------------
    def error(self, node, message):
        line = getattr(node, "line", None)
        raise SemanticError(f"{self.label} semantic error at line {line or '?'}: {message}")

    def warn(self, node, message, severity="warning"):
        self.issues.append({"severity": severity, "message": message, "line": getattr(node, "line", None)})

    # ---- scopes ----------------------------------------------------------
    def lookup(self, name):
        for scope in reversed(self.scopes):
            if name in scope: return scope[name]
        return None

    def declare(self, node, name, type_, kind, const=False, size=None, const_value=None):
        if name in self.scopes[-1]:
            self.error(node, f"redeclaration of '{name}'")
        count = self.used_names.get(name, 0) + 1
        self.used_names[name] = count
        uniq = name if count == 1 else f"{name}_{count}"
        if re.fullmatch(r"[tL]\d+", uniq): uniq += "_v"          # never collide with compiler temporaries/labels
        sym = Symbol(name, uniq, type_, kind, node.line, self.current.name if self.current else "global",
                     const, size, const_value)
        self.scopes[-1][name] = sym
        key = uniq if uniq not in self.symbols else f"{uniq} ({sym.scope})"
        self.symbols[key] = {"kind": kind, "type": type_ + ("[]" if kind == "array" else ""), "line": node.line,
                              "scope": sym.scope}
        return sym

    # ---- program ---------------------------------------------------------
    def analyze(self, root):
        for node in root.kids:
            if node.kind == "InclusionDirective":
                self.includes.add(re.search(r'[<"]\s*([^>"]+?)\s*[>"]', node.detail).group(1))
            elif node.kind == "UsingDirectiveDecl":
                self.using_std = True
            elif node.kind in ("FunctionDecl", "FunctionProto"):
                self.function(node)
        main = self.functions.get("main")
        if main is None or not main.defined:
            raise SemanticError(f"{self.label} semantic error: undefined reference to 'main' - every program needs int main()")
        if main.ret != "int":
            self.warn(root, "'main' should return int", "warning")
        root.main_info = main
        return self

    def function(self, fn):
        params = [p.type for p in fn.params]
        existing = self.functions.get(fn.name)
        if existing:
            if existing.params != params or existing.ret != fn.type:
                self.error(fn, f"conflicting declaration of function '{fn.name}'")
            if existing.defined and fn.kind == "FunctionDecl":
                self.error(fn, f"redefinition of function '{fn.name}'")
            if fn.kind == "FunctionDecl": existing.defined = True
        else:
            self.functions[fn.name] = FuncInfo(fn.name, fn.type, params, fn.kind == "FunctionDecl")
        self.symbols[f"{fn.name}()"] = {"kind": "function", "type": fn.type, "line": fn.line, "scope": "global"}
        if fn.kind != "FunctionDecl": return
        self.current = fn
        fn.params_syms = []
        self.scopes = [{}]
        if fn.name == "main" and fn.type == "int" and len(fn.params) not in (0,):
            raise Unsupported("main() with command-line parameters")
        for p in fn.params:
            if p.name is None: self.error(p, "parameter name omitted")
            fn.params_syms.append(self.declare(p, p.name, p.type, "parameter"))
        for stmt in fn.body.kids: self.statement(stmt)
        fn.has_return = any(s.kind == "ReturnStmt" for s in fn.body.kids)
        if fn.type != "void" and fn.name != "main" and not fn.has_return:
            self.warn(fn, f"control reaches end of non-void function '{fn.name}' (no return statement)")
        if fn.name == "main" and not fn.has_return:
            self.warn(fn, "main() has no return statement: C99/C++ implicitly return 0 - add 'return 0;' to be explicit", "info")
        self.scopes = []; self.current = None
        self.used_names = {}
        # names are unique per function, but function names stay visible: restore function symbols only
        # (variables of different functions never conflict because TAC is emitted per function)

    # ---- statements --------------------------------------------------------
    def block(self, node):
        self.scopes.append({})
        for s in node.kids: self.statement(s)
        self.scopes.pop()

    def statement(self, n):
        k = n.kind
        if k == "CompoundStmt": self.block(n)
        elif k == "DeclStmt":
            for d in n.kids: self.var_decl(d)
        elif k == "ExprStmt":
            self.expr(n.expr, statement=True)
        elif k == "NullStmt": pass
        elif k == "IfStmt":
            self.condition(n.cond)
            self.scoped(n.then)
            if n.other: self.scoped(n.other)
        elif k in ("WhileStmt", "DoStmt"):
            self.condition(n.cond); self.loop(n, n.body)
        elif k == "ForStmt":
            self.scopes.append({})
            if n.init: self.statement(n.init)
            if n.cond: self.condition(n.cond)
            for s in n.steps: self.expr(s, statement=True)
            self.loop(n, n.body)
            self.scopes.pop()
        elif k in ("BreakStmt", "ContinueStmt"):
            if self.loop_depth == 0:
                self.error(n, f"'{n.detail}' statement not within a loop")
        elif k == "ReturnStmt": self.return_stmt(n)
        elif k == "CoutStmt": self.cout(n)
        else: raise Unsupported(f"statement {k}")

    def scoped(self, stmt):
        self.scopes.append({}); self.statement(stmt); self.scopes.pop()

    def loop(self, n, body):
        self.loop_count += 1
        self.loop_depth += 1
        self.scoped(body)
        self.loop_depth -= 1
        cond = getattr(n, "cond", None)
        always_true = cond is None or (cond.kind in ("IntegerLiteral", "CXXBoolLiteralExpr") and cond.value != 0)
        if always_true and not self.exits_loop(body):
            self.warn(n, "loop condition is always true and the body has no break/return - possible infinite loop")

    def exits_loop(self, node, nested=False):
        if node.kind == "ReturnStmt": return True
        if node.kind == "BreakStmt" and not nested: return True
        inner = nested or node.kind in ("WhileStmt", "DoStmt", "ForStmt")
        return any(self.exits_loop(c, inner) for c in node.kids if hasattr(c, "kind"))

    def condition(self, c):
        t = self.expr(c)
        if t not in NUMERIC: self.error(c, f"condition must be a number or comparison, found {t}")

    def return_stmt(self, n):
        ret = self.current.type
        if n.value is None:
            if ret != "void": self.warn(n, f"'return' with no value in function returning {ret}")
            return
        t = self.expr(n.value)
        if ret == "void": self.error(n, "return with a value in function returning void")
        if t not in NUMERIC: self.error(n, f"cannot return a {t}")
        self.narrowing(n, t, ret)

    def narrowing(self, node, src, dst):
        if src == "double" and dst in ("int", "char", "bool"):
            self.warn(node, f"implicit conversion from double to {dst} loses the fractional part")

    def var_decl(self, d):
        if d.is_array:
            size = self.const_int(d.size) if d.size is not None else None
            if d.size is not None:
                self.expr(d.size)
                if size is None: raise Unsupported("variable-length arrays")
                if size <= 0: self.error(d, f"size of array '{d.name}' must be positive")
            items = d.init.items if d.init is not None else []
            if size is None: size = len(items)
            if size == 0: self.error(d, f"zero-size array '{d.name}'")
            if size > MAX_ARRAY: raise Unsupported("very large arrays")
            if len(items) > size: self.warn(d, f"excess elements in array initializer for '{d.name}'")
            for it in items:
                t = self.expr(it)
                if t not in NUMERIC: self.error(it, "array initializer must be numeric")
                self.narrowing(it, t, d.type)
            d.sym = self.declare(d, d.name, d.type, "array", d.const, size)
            d.array_size = size
            return
        # initializer is evaluated before the name is in scope (so `int x = x;` is flagged by name lookup)
        t = None
        if d.init is not None:
            t = self.expr(d.init)
            if t not in NUMERIC: self.error(d, f"cannot initialize '{d.name}' with a {t}")
            self.narrowing(d.init, t, d.type)
        elif d.const:
            self.error(d, f"uninitialized const '{d.name}'")
        cv = self.const_int(d.init) if (d.const and d.init is not None and d.type == "int") else None
        d.sym = self.declare(d, d.name, d.type, "variable", d.const, None, cv)

    def const_int(self, n):
        if n is None: return None
        k = n.kind
        if k == "IntegerLiteral": return n.value
        if k == "CharacterLiteral": return n.value
        if k == "DeclRefExpr":
            s = self.lookup(n.name)
            return s.const_value if s is not None and s.kind == "variable" else None
        if k == "UnaryOperator" and not getattr(n, "incdec", False):
            v = self.const_int(n.operand)
            if v is None: return None
            return {"-": -v, "+": v, "!": int(not v)}[n.op]
        if k == "BinaryOperator" and not n.is_assign:
            a, b = self.const_int(n.left), self.const_int(n.right)
            if a is None or b is None: return None
            try:
                return {"+": a + b, "-": a - b, "*": a * b, "/": int(a / b) if b else None,
                        "%": (a - b * int(a / b)) if b else None}.get(n.op)
            except Exception:
                return None
        return None

    # ---- expressions -------------------------------------------------------
    def expr(self, n, statement=False):
        t = self._expr(n, statement)
        n.type = t
        return t

    def _expr(self, n, statement):
        k = n.kind
        if k in ("IntegerLiteral", "FloatingLiteral", "CharacterLiteral", "CXXBoolLiteralExpr", "StringLiteral"):
            return n.type
        if k == "DeclRefExpr": return self.name_ref(n)
        if k == "ArraySubscriptExpr":
            sym = self.lookup(n.base.name)
            if sym is None: self.undeclared(n.base)
            if sym.kind != "array": self.error(n, f"subscripted value '{n.base.name}' is not an array")
            it = self.expr(n.index)
            if it not in ("int", "char", "bool"): self.error(n.index, "array subscript is not an integer")
            n.sym = sym
            v = self.const_int(n.index)
            if v is not None and not (0 <= v < sym.size):
                self.warn(n, f"array index {v} is outside the bounds of '{sym.name}[{sym.size}]'")
            return sym.type
        if k == "CallExpr": return self.call(n, statement)
        if k == "CStyleCastExpr":
            t = self.expr(n.operand)
            if t not in NUMERIC: self.error(n, f"cannot cast a {t}")
            return n.type
        if k == "UnaryOperator":
            if getattr(n, "incdec", False): return self.incdec(n)
            t = self.expr(n.operand)
            if t not in NUMERIC: self.error(n, f"invalid operand to unary '{n.op}' (have {t})")
            return "int" if n.op == "!" else ("int" if t in ("char", "bool") else t)
        if k == "BinaryOperator":
            return self.assign(n) if n.is_assign else self.binary(n)
        raise Unsupported(f"expression {k}")

    def undeclared(self, ref):
        name = ref.name
        if name in ("cout", "endl", "cin", "cerr") :
            if self.language == "cpp" and name in ("cout", "endl"):
                self.error(ref, f"'{name}' was not declared in this scope - add 'using namespace std;' or write std::{name}")
            raise Unsupported(f"'{name}'")
        if name in self.functions or name in ("printf", "puts", "putchar"):
            self.error(ref, f"'{name}' is a function; use it with parentheses")
        self.error(ref, f"'{name}' was not declared in this scope")

    def name_ref(self, n):
        sym = self.lookup(n.name)
        if sym is None: self.undeclared(n)
        if sym.kind == "array": raise Unsupported("using an array as a value (pointer decay)")
        n.sym = sym
        return sym.type

    def incdec(self, n):
        target = n.operand
        if target.kind not in ("DeclRefExpr", "ArraySubscriptExpr"):
            self.error(n, f"operand of '{n.op}' must be a variable")
        t = self.expr(target)
        self.check_writable(target)
        if t == "bool": self.warn(n, "incrementing a bool is deprecated")
        return t

    def check_writable(self, target):
        sym = getattr(target, "sym", None)
        if sym is not None and sym.const:
            self.error(target, f"assignment of read-only variable '{sym.name}'")

    def assign(self, n):
        if n.left.kind not in ("DeclRefExpr", "ArraySubscriptExpr"):
            self.error(n, "left side of assignment must be a variable or array element")
        lt = self.expr(n.left)
        self.check_writable(n.left)
        rt = self.expr(n.right)
        if rt not in NUMERIC: self.error(n, f"cannot assign a {rt} to a {lt}")
        if n.op == "%=" and "double" in (lt, rt): self.error(n, "invalid operands to '%=' (floating point)")
        if n.op in ("/=",) and n.right.kind in ("IntegerLiteral",) and n.right.value == 0:
            self.warn(n, "division by zero")
        if n.op == "=": self.narrowing(n, rt, lt)
        elif arith_type(lt, rt) == "double" and lt != "double": self.narrowing(n, "double", lt)
        return lt

    def binary(self, n):
        a, b = self.expr(n.left), self.expr(n.right)
        for side, t in ((n.left, a), (n.right, b)):
            if t not in NUMERIC: self.error(n, f"invalid operand to binary '{n.op}' (have {t})")
        if n.op in ("<", ">", "<=", ">=", "==", "!=", "&&", "||"): return "int"
        if n.op == "%" and "double" in (a, b):
            self.error(n, "invalid operands to binary % (have floating-point type)")
        if n.op in ("/", "%") and n.right.kind == "IntegerLiteral" and n.right.value == 0:
            self.warn(n, "division by zero")
        if n.op == "=" : self.error(n, "unexpected '='")
        return arith_type(a, b)

    def call(self, n, statement):
        name = n.name
        local = self.lookup(name)
        if local is not None: self.error(n, f"'{name}' is not a function")
        if name in ("printf", "puts", "putchar"):
            if not (self.includes & STDIO_HEADERS):
                hdr = "<stdio.h>" if self.language == "c" else "<cstdio> or <stdio.h>"
                self.error(n, f"implicit declaration of function '{name}' - add #include {hdr}")
            if not statement: raise Unsupported(f"using the return value of {name}()")
            return self.stdio_call(n, name)
        info = self.functions.get(name)
        if info is None:
            if name in ("scanf", "sqrt", "pow", "abs", "rand", "srand", "time", "strlen", "getchar", "malloc", "free", "exit", "fabs"):
                raise Unsupported(f"library function {name}()")
            self.error(n, f"implicit declaration of function '{name}' - declare it (prototype) before use")
        if len(n.args) != len(info.params):
            self.error(n, f"function '{name}' expects {len(info.params)} argument(s) but {len(n.args)} given")
        for arg, ptype in zip(n.args, info.params):
            t = self.expr(arg)
            if t not in NUMERIC: self.error(arg, f"argument to '{name}' must be a number, found {t}")
            self.narrowing(arg, t, ptype)
        n.info = info
        return info.ret

    def stdio_call(self, n, name):
        if name == "putchar":
            if len(n.args) != 1: self.error(n, "putchar() takes exactly one argument")
            if self.expr(n.args[0]) not in NUMERIC: self.error(n, "putchar() needs a character")
            return "int"
        if not n.args: self.error(n, f"{name}() needs a string argument")
        first = n.args[0]
        if first.kind != "StringLiteral":
            raise Unsupported(f"{name}() with a non-literal format")
        self.expr(first)
        if name == "puts":
            if len(n.args) != 1: self.error(n, "puts() takes exactly one argument")
            return "int"
        specs = self.format_specs(first.text)
        extra = n.args[1:]
        for a in extra:
            t = self.expr(a)
            if t == "string": raise Unsupported("string arguments to printf")
            if t not in NUMERIC: self.error(a, f"printf argument must be a number, found {t}")
        if len(specs) != len(extra):
            self.warn(n, f"printf format has {len(specs)} conversion(s) but {len(extra)} argument(s) were given")
        else:
            for spec, a in zip(specs, extra):
                if spec in "di" and a.type == "double": self.warn(a, f"%{spec} expects an int but the argument is a double (use %f)")
                if spec in "fFeEgG" and a.type != "double": self.warn(a, f"%{spec} expects a double but the argument is {a.type} (use %d)")
                if spec == "s": raise Unsupported("%s conversions")
        n.specs = specs
        return "int"

    @staticmethod
    def format_specs(fmt):
        specs = []
        for m in re.finditer(r"%(?:%|[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z|j|t|L)?([diouxXeEfFgGcsp]))", fmt):
            if m.group(1):
                if "*" in m.group(0): raise Unsupported("printf '*' width")
                specs.append(m.group(1))
        return specs

    def cout(self, n):
        if "iostream" not in self.includes:
            self.error(n, "'cout' is not declared - add #include <iostream>")
        if not n.qualified and not self.using_std:
            self.error(n, "'cout' was not declared in this scope - add 'using namespace std;' or write std::cout")
        for it in n.items:
            if it.kind == "DeclRefExpr" and it.name == "endl" and self.lookup("endl") is None:
                if not (self.using_std or it.qualified):
                    self.error(it, "'endl' was not declared in this scope - add 'using namespace std;' or write std::endl")
                it.is_endl = True; it.type = "void"
                continue
            if self.expr(it) == "void": self.error(it, "cannot print a void value")
