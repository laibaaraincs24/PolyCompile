"""Stage 2 - recursive-descent parser for the C / C++ subset.

Supported: #include, ``using namespace std;`` (C++), functions with scalar
parameters, scalar and 1-D array variables, arithmetic / comparison / logical
operators, assignment and ++/--, if/else, ``for``, ``while``, ``do-while``,
break/continue/return, ``printf``/``puts``/``putchar`` and ``cout << ... << endl``.
Everything else raises ``Unsupported`` so the native toolchain can take over.
"""
import re
from .errors import Unsupported, decode_escapes

TYPE_WORDS = {"int", "long", "short", "char", "float", "double", "unsigned", "signed", "void", "const", "bool", "_Bool"}
ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%="}
UNSUPPORTED_OPS = {"&", "|", "^", "~", "?", "<<=", ">>=", "->", ".", "<<", ">>", "&=", "|=", "^="}
UNSUPPORTED_STMT = {"switch", "goto", "case", "default", "struct", "union", "enum", "typedef", "class", "template",
                    "namespace", "try", "throw", "static", "extern", "register", "inline", "auto", "volatile", "sizeof",
                    "new", "delete", "using", "public", "private", "protected", "virtual"}
KNOWN_HEADERS = {"stdio.h", "stdlib.h", "math.h", "string.h", "stdbool.h", "cstdio", "cstdlib", "cmath", "cstring", "iostream"}


class Node:
    """Generic AST node. ``kind`` follows Clang's naming so the AST viewer reads naturally."""

    def __init__(self, kind, tok=None, detail="", kids=None, **attrs):
        self.kind, self.detail = kind, detail
        self.line = tok.line if tok else None
        self.col = tok.col if tok else None
        self.kids = kids or []
        self.__dict__.update(attrs)

    def to_dict(self):
        return {"name": self.kind, "detail": self.detail or self.kind, "line": self.line, "column": self.col,
                "children": [k.to_dict() for k in self.kids if isinstance(k, Node)]}


class Parser:
    def __init__(self, tokens, language):
        self.toks = [t for t in tokens if t.kind != "COMMENT"]
        self.i = 0
        self.cpp = language == "cpp"
        self.label = "C++" if self.cpp else "C"
        self.stdbool = False
        self.pending = []        # constructs that are still being parsed (for partial-tree recovery on errors)
        self.root = None
        self.error_tok = None

    def partial_tree(self):
        """AST built *before* the syntax error: completed nodes plus the chain of constructs left open.
        Returns (tree_dict, deepest_open_node_dict) or (None, None)."""
        if self.root is None: return None, None
        top = self.root.to_dict(); cur = top
        for n in self.pending:
            d = n.to_dict(); cur["children"].append(d); cur = d
        return top, cur

    # ---- token helpers -------------------------------------------------
    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else None

    def at(self, value, k=0):
        t = self.peek(k)
        return t is not None and t.value == value and t.kind not in ("STRING", "CHARACTER")

    def next(self):
        t = self.peek()
        if t is None: self.fail("unexpected end of file")
        self.i += 1
        return t

    def fail(self, message, tok=None):
        tok = tok or self.peek() or (self.toks[-1] if self.toks else None)
        where = f" at line {tok.line}, column {tok.col}" if tok else ""
        self.error_tok = tok
        raise SyntaxError(f"{self.label} syntax error{where}: {message}")

    def expect(self, value, context=""):
        t = self.peek()
        if t is not None and t.value == value and t.kind not in ("STRING", "CHARACTER"):
            self.i += 1; return t
        if t is None:
            self.fail(f"expected '{value}' before end of file{context}", self.toks[-1])
        if value in (";", ")", "]") and self.i > 0:   # gcc reports a missing ; / ) after the previous token
            prev = self.toks[self.i - 1]
            self.fail(f"expected '{value}' before '{t.value}'{context}", prev)
        self.fail(f"expected '{value}' before '{t.value}'{context}")

    def ident(self, what="identifier"):
        t = self.peek()
        if t is None or t.kind != "IDENTIFIER":
            self.fail(f"expected {what} before '{t.value if t else 'end of file'}'")
        self.i += 1
        return t

    def is_type_start(self, k=0):
        t = self.peek(k)
        if t is None or t.kind != "KEYWORD" and t.kind != "IDENTIFIER": return False
        if t.value in ("bool", "_Bool"):
            return self.cpp or self.stdbool or t.value == "_Bool"
        return t.value in TYPE_WORDS

    # ---- program ---------------------------------------------------------
    def parse_program(self):
        root = Node("TranslationUnitDecl", self.peek(), "Translation unit")
        root.includes, root.using_std = [], False
        self.root = root
        while self.peek() is not None:
            t = self.peek()
            if t.kind == "PREPROCESSOR":
                root.kids.append(self.directive(root))
            elif t.value == "using" and self.cpp:
                root.kids.append(self.using_directive(root))
            elif self.is_type_start():
                root.kids.append(self.top_level_decl())
            elif t.value in UNSUPPORTED_STMT or t.kind == "KEYWORD":
                raise Unsupported(f"'{t.value}' declarations")
            else:
                self.fail(f"expected declaration before '{t.value}'")
        return root

    def directive(self, root):
        t = self.next()
        m = re.fullmatch(r'#\s*include\s*([<"])\s*([^>"]+?)\s*[>"]', t.value)
        if not m:
            raise Unsupported(f"preprocessor directive '{t.value.split()[0]}'")
        header = m.group(2)
        if header not in KNOWN_HEADERS:
            raise Unsupported(f"header <{header}>")
        if header == "stdbool.h": self.stdbool = True
        root.includes.append(header)
        return Node("InclusionDirective", t, t.value)

    def using_directive(self, root):
        t = self.next()
        self.expect("namespace")
        name = self.ident("namespace name")
        if name.value != "std": raise Unsupported(f"namespace {name.value}")
        self.expect(";")
        root.using_std = True
        return Node("UsingDirectiveDecl", t, "using namespace std")

    # ---- declarations ----------------------------------------------------
    def type_spec(self):
        first = self.peek(); words = []; const = False
        while self.is_type_start():
            w = self.next().value
            if w == "const": const = True
            else: words.append(w)
        if not words: self.fail(f"expected a type before '{self.peek().value if self.peek() else 'end of file'}'", first)
        if self.at("*") or self.at("&"):
            raise Unsupported("pointers and references")
        base = ("void" if "void" in words else "bool" if ("bool" in words or "_Bool" in words) else
                "double" if ("double" in words or "float" in words) else "char" if "char" in words else "int")
        return base, " ".join(words), const

    def top_level_decl(self):
        start = self.peek()
        base, spelled, const = self.type_spec()
        name = self.ident("function name")
        if not self.at("("):
            raise Unsupported("global variables")
        return self.function(start, base, spelled, name)

    def function(self, start, base, spelled, name):
        self.expect("(")
        params = []
        if self.at("void") and self.at(")", 1):
            self.next()
        elif not self.at(")"):
            while True:
                pstart = self.peek()
                pbase, pspelled, pconst = self.type_spec()
                if pbase == "void": self.fail("parameter has incomplete type 'void'", pstart)
                pname = self.ident("parameter name") if self.peek() and self.peek().kind == "IDENTIFIER" else None
                if self.at("[") or self.at("*"): raise Unsupported("array and pointer parameters")
                params.append(Node("ParmVarDecl", pname or pstart, f"{pspelled} {pname.value if pname else ''}".strip(),
                                   name=pname.value if pname else None, type=pbase, spelled=pspelled))
                if self.at(","): self.next(); continue
                break
        self.expect(")")
        sig = f"{spelled} {name.value}({', '.join(p.spelled for p in params)})"
        fn = Node("FunctionDecl", start, sig, params[:], name=name.value, type=base, params=params, spelled=spelled,
                  body=None, name_tok=name)
        if self.at(";"):
            self.next(); fn.kind = "FunctionProto"; fn.detail = sig; return fn
        if not self.at("{"):
            self.fail(f"expected ';' or '{{' before '{self.peek().value if self.peek() else 'end of file'}'")
        self.pending.append(fn)
        fn.body = self.block()
        fn.kids.append(fn.body)
        self.pending.pop()
        return fn

    def declaration(self, require_semicolon=True):
        start = self.peek()
        base, spelled, const = self.type_spec()
        if base == "void": self.fail("variable has incomplete type 'void'", start)
        stmt = Node("DeclStmt", start, f"{spelled} declaration")
        while True:
            name = self.ident("variable name")
            decl = Node("VarDecl", name, f"{spelled} {name.value}", name=name.value, type=base, spelled=spelled,
                        const=const, is_array=False, size=None, init=None, name_tok=name)
            if self.at("["):
                self.next(); decl.is_array = True
                if not self.at("]"): decl.size = self.expression()
                self.expect("]")
                if self.at("["): raise Unsupported("multi-dimensional arrays")
                decl.detail += "[]"
            if self.at("="):
                self.next()
                if self.at("{"):
                    if not decl.is_array: self.fail("scalar initialized with braces", self.peek())
                    open_tok = self.next(); items = []
                    while not self.at("}"):
                        items.append(self.assignment())
                        if self.at(","): self.next()
                        else: break
                    self.expect("}")
                    decl.init = Node("InitListExpr", open_tok, "{...}", items, items=items)
                    decl.kids.append(decl.init)
                else:
                    if self.peek() and self.peek().kind == "STRING": raise Unsupported("string/char-array variables")
                    decl.init = self.assignment(); decl.kids.append(decl.init)
            elif self.at("{") or self.at("("):
                raise Unsupported("constructor / brace initialisation")
            elif self.at(":"):
                raise Unsupported("range-based for")
            if decl.is_array and decl.size is None and decl.init is None:
                self.fail("array size missing", name)
            if decl.is_array and decl.size is not None: decl.kids.insert(0, decl.size)
            stmt.kids.append(decl)
            if self.at(","): self.next(); continue
            break
        if require_semicolon: self.expect(";")
        return stmt

    # ---- statements --------------------------------------------------------
    def block(self):
        open_tok = self.expect("{")
        blk = Node("CompoundStmt", open_tok, "{ ... }")
        self.pending.append(blk)
        while not self.at("}"):
            if self.peek() is None: self.fail("expected '}' before end of file", self.toks[-1])
            blk.kids.append(self.statement())
        blk.end_line = self.next().line
        self.pending.pop()
        return blk

    def statement(self):
        t = self.peek()
        v = t.value
        if t.kind in ("STRING", "CHARACTER", "NUMBER"): return self.expr_statement()
        if v == "{": return self.block()
        if v == ";": self.next(); return Node("NullStmt", t, ";")
        if v == "if": return self.if_stmt()
        if v == "while": return self.while_stmt()
        if v == "do": return self.do_stmt()
        if v == "for": return self.for_stmt()
        if v == "return": return self.return_stmt()
        if v in ("break", "continue"):
            self.next(); self.expect(";")
            return Node("BreakStmt" if v == "break" else "ContinueStmt", t, v)
        if self.is_type_start(): return self.declaration()
        if v in UNSUPPORTED_STMT and t.kind == "KEYWORD": raise Unsupported(f"'{v}' statements")
        if self.cpp and (v == "cout" or (v == "std" and self.at("::", 1) and self.peek(2) and self.peek(2).value == "cout")):
            return self.cout_stmt()
        return self.expr_statement()

    def expr_statement(self):
        e = self.expression()
        self.expect(";")
        return self._wrap_expr(e)

    def _wrap_expr(self, e):
        n = Node("ExprStmt", None, "expression statement", [e], expr=e)
        n.line, n.col = e.line, e.col
        return n

    def paren_condition(self):
        self.expect("(")
        c = self.expression()
        self.expect(")")
        return c

    def if_stmt(self):
        t = self.next(); cond = self.paren_condition()
        node = Node("IfStmt", t, "if", [cond], cond=cond, then=None, other=None)
        self.pending.append(node)
        node.then = self.statement(); node.kids.append(node.then)
        if self.at("else"):
            self.next(); node.other = self.statement(); node.kids.append(node.other)
        self.pending.pop()
        return node

    def while_stmt(self):
        t = self.next(); cond = self.paren_condition()
        node = Node("WhileStmt", t, "while", [cond], cond=cond, body=None)
        self.pending.append(node)
        node.body = self.statement(); node.kids.append(node.body)
        self.pending.pop()
        return node

    def do_stmt(self):
        t = self.next()
        node = Node("DoStmt", t, "do ... while", [], cond=None, body=None)
        self.pending.append(node)
        body = self.statement(); node.kids.append(body)
        if not self.at("while"): self.fail(f"expected 'while' before '{self.peek().value if self.peek() else 'end of file'}'")
        self.next(); cond = self.paren_condition(); self.expect(";")
        node.body, node.cond = body, cond; node.kids.append(cond)
        self.pending.pop()
        return node

    def for_stmt(self):
        t = self.next(); self.expect("(")
        init = None
        if self.at(";"): self.next()
        elif self.is_type_start(): init = self.declaration()
        else:
            init = self.expr_statement()
        cond = None
        if not self.at(";"): cond = self.expression()
        self.expect(";")
        steps = []
        if not self.at(")"):
            while True:
                steps.append(self.expression())
                if self.at(","): self.next(); continue
                break
        self.expect(")")
        kids = [x for x in (init, cond, *steps) if x is not None]
        node = Node("ForStmt", t, "for", kids, init=init, cond=cond, steps=steps, body=None)
        self.pending.append(node)
        node.body = self.statement(); node.kids.append(node.body)
        self.pending.pop()
        return node

    def return_stmt(self):
        t = self.next(); value = None
        if not self.at(";"): value = self.expression()
        self.expect(";")
        return Node("ReturnStmt", t, "return", [value] if value else [], value=value)

    def cout_stmt(self):
        t = self.peek(); qualified = t.value == "std"; self.parse_name_token()   # cout / std::cout
        items = []
        while self.at("<<"):
            self.next()
            item = self.additive()
            items.append(item)
        if not items: self.fail("expected '<<' after 'cout'")
        self.expect(";")
        return Node("CoutStmt", t, "cout << ...", items, items=items, qualified=qualified)

    def parse_name_token(self):
        t = self.next()
        if t.value == "std":
            self.expect("::"); t = self.next()
        return t

    # ---- expressions -----------------------------------------------------
    def expression(self):
        return self.assignment()

    def assignment(self):
        left = self.logical_or()
        t = self.peek()
        if t and t.value in ASSIGN_OPS and t.kind == "OPERATOR":
            self.next(); right = self.assignment()
            return Node("BinaryOperator", t, t.value if t.value == "=" else f"{t.value} (compound)", [left, right],
                        op=t.value, left=left, right=right, is_assign=True)
        if t and t.value in UNSUPPORTED_OPS and t.kind == "OPERATOR" and t.value.endswith("="):
            raise Unsupported(f"operator {t.value}")
        return left

    def _binary(self, sub, ops):
        left = sub()
        while self.peek() and self.peek().value in ops and self.peek().kind in ("OPERATOR", "SYMBOL"):
            t = self.next(); right = sub()
            left = Node("BinaryOperator", t, t.value, [left, right], op=t.value, left=left, right=right, is_assign=False)
        return left

    def logical_or(self): return self._binary(self.logical_and, {"||"})
    def logical_and(self): return self._binary(self.equality, {"&&"})
    def equality(self): return self._binary(self.relational, {"==", "!="})
    def relational(self): return self._binary(self.additive, {"<", ">", "<=", ">="})
    def additive(self): return self._binary(self.multiplicative, {"+", "-"})
    def multiplicative(self): return self._binary(self.unary, {"*", "/", "%"})

    def unary(self):
        t = self.peek()
        if t is None: self.fail("expected expression before end of file", self.toks[-1])
        if t.kind == "OPERATOR" and t.value in ("!", "-", "+"):
            self.next(); operand = self.unary()
            return Node("UnaryOperator", t, t.value, [operand], op=t.value, operand=operand)
        if t.kind == "OPERATOR" and t.value in ("++", "--"):
            self.next(); operand = self.unary()
            return Node("UnaryOperator", t, f"prefix {t.value}", [operand], op=t.value, operand=operand, prefix=True, incdec=True)
        if t.value == "(" and self.is_type_start(1):
            self.next(); base, spelled, const = self.type_spec(); self.expect(")")
            if base == "void": raise Unsupported("cast to void")
            operand = self.unary()
            return Node("CStyleCastExpr", t, f"({spelled})", [operand], type=base, spelled=spelled, operand=operand)
        if t.value in UNSUPPORTED_OPS or (t.value == "*" and False):
            raise Unsupported(f"operator '{t.value}'")
        if t.value == "sizeof": raise Unsupported("sizeof")
        return self.postfix()

    def postfix(self):
        e = self.primary()
        while True:
            t = self.peek()
            if t is None: break
            if t.value == "[" and t.kind == "SYMBOL":
                self.next(); idx = self.expression(); self.expect("]")
                if e.kind != "DeclRefExpr": raise Unsupported("indexing a non-variable")
                e = Node("ArraySubscriptExpr", t, "[]", [e, idx], base=e, index=idx)
            elif t.value == "(" and t.kind == "SYMBOL":
                if e.kind != "DeclRefExpr": raise Unsupported("calling a non-function")
                self.next(); args = []
                if not self.at(")"):
                    while True:
                        args.append(self.assignment())
                        if self.at(","): self.next(); continue
                        break
                self.expect(")")
                e = Node("CallExpr", e, e.name if hasattr(e, "name") else "call", args, name=e.name, args=args, callee_tok=e)
                e.line, e.col = e.callee_tok.line, e.callee_tok.col
            elif t.kind == "OPERATOR" and t.value in ("++", "--"):
                self.next()
                e = Node("UnaryOperator", t, f"postfix {t.value}", [e], op=t.value, operand=e, prefix=False, incdec=True)
            elif t.value in (".", "->"):
                raise Unsupported("member access")
            else:
                break
        return e

    def primary(self):
        t = self.next()
        if t.kind == "NUMBER": return self.number(t)
        if t.kind == "STRING":
            raw = t.value[1:-1]; last = t
            while self.peek() and self.peek().kind == "STRING":
                raw += self.next().value[1:-1]
            return Node("StringLiteral", t, t.value if len(raw) < 30 else t.value[:30] + '..."', value=raw,
                        type="string", text=raw)
        if t.kind == "CHARACTER":
            body = t.value[1:-1]
            val = decode_escapes(body)
            if len(val) != 1: raise Unsupported("multi-character constants")
            return Node("CharacterLiteral", t, t.value, value=ord(val), type="char", raw=body)
        if t.value == "(":
            e = self.expression(); self.expect(")")
            return e
        if t.kind in ("IDENTIFIER", "KEYWORD"):
            if t.value in ("true", "false") and t.kind == "KEYWORD" or (t.value in ("true", "false") and self.stdbool):
                return Node("CXXBoolLiteralExpr", t, t.value, value=1 if t.value == "true" else 0, type="bool")
            if t.value == "std" and self.at("::"):
                self.next(); inner = self.next()
                if inner.value not in ("cout", "endl"): raise Unsupported(f"std::{inner.value}")
                return Node("DeclRefExpr", inner, f"std::{inner.value}", name=inner.value, qualified=True, ident=inner)
            if t.kind == "KEYWORD" and t.value not in ("true", "false"):
                if t.value in UNSUPPORTED_STMT or t.value in TYPE_WORDS:
                    raise Unsupported(f"'{t.value}' in an expression")
                self.fail(f"expected expression before '{t.value}'", t)
            return Node("DeclRefExpr", t, t.value, name=t.value, qualified=False, ident=t)
        if t.value in UNSUPPORTED_OPS or t.value in ("*",):
            raise Unsupported(f"operator '{t.value}'")
        self.fail(f"expected expression before '{t.value}'", t)

    def number(self, t):
        text = t.value
        if re.fullmatch(r"0[xX][0-9a-fA-F]+[uUlL]*", text):
            return Node("IntegerLiteral", t, text, value=int(re.sub(r"[uUlL]+$", "", text), 16), type="int")
        if re.search(r"[.eE]", text) or text[-1] in "fF":
            try: val = float(re.sub(r"[fFlL]$", "", text))
            except ValueError: self.fail(f"invalid number '{text}'", t)
            return Node("FloatingLiteral", t, text, value=val, type="double")
        digits = re.sub(r"[uUlL]+$", "", text)
        if not digits.isdigit():
            self.fail(f"invalid suffix on integer constant '{text}'", t)
        if len(digits) > 1 and digits.startswith("0"):
            try: return Node("IntegerLiteral", t, text, value=int(digits, 8), type="int")
            except ValueError: self.fail(f"invalid digit in octal constant '{text}'", t)
        return Node("IntegerLiteral", t, text, value=int(digits), type="int")
