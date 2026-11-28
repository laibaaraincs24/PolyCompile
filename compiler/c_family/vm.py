"""A small interpreter for the subset's TAC.

It gives the educational pipeline a real, observable result (the program's output) without
needing GCC/Clang, and lets the test-suite prove that optimization preserves behaviour.
Integers are unbounded Python ints (no 32-bit overflow emulation).
"""
import re
from . import tac
from .errors import decode_escapes

MAX_STEPS = 400_000
MAX_OUTPUT = 20_000
MAX_DEPTH = 200


class VMError(RuntimeError):
    pass


def _c_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def format_printf(fmt, args):
    """Subset of C's printf: %d %i %u %ld %lld %f %lf %e %g %c %x %X %o %%."""
    args = list(args); out = []; pos = 0
    for m in re.finditer(r"%(?:%|([-+ #0]*\d*(?:\.\d+)?)(?:hh|h|ll|l|z|j|t|L)?([diouxXeEfFgGc]))", fmt):
        out.append(fmt[pos:m.start()]); pos = m.end()
        if m.group(0) == "%%": out.append("%"); continue
        flags, conv = m.group(1) or "", m.group(2)
        if not args: raise VMError("printf has more conversions than arguments")
        a = args.pop(0)
        if conv == "c": out.append(("%" + flags.replace("0", "") + "s") % chr(int(a) & 0xFF))
        elif conv in "di": out.append(("%" + flags + "d") % int(a))
        elif conv == "u": out.append(("%" + flags + "d") % (int(a) & 0xFFFFFFFF))
        elif conv in "oxX": out.append(("%" + flags + conv) % (int(a) & 0xFFFFFFFF))
        else: out.append(("%" + flags + conv) % float(a))
    out.append(fmt[pos:])
    return "".join(out)


def _fmt_cout(v):
    if isinstance(v, float):
        return "%g" % v
    return str(v)


class VM:
    def __init__(self, lines, max_steps=MAX_STEPS):
        self.code = [tac.parse(x) for x in lines]
        self.max_steps, self.steps = max_steps, 0
        self.out = []; self.out_len = 0
        self.funcs, self.labels = {}, {}
        fname = None
        for idx, i in enumerate(self.code):
            if i[0] == "fbegin": self.funcs[i[1]] = (idx, i[2]); fname = i[1]
            elif i[0] == "label": self.labels[(fname, i[1])] = idx
            elif i[0] == "fend": fname = None
        self.fn_of = {}
        cur = None
        for idx, i in enumerate(self.code):
            if i[0] == "fbegin": cur = i[1]
            self.fn_of[idx] = cur

    def write(self, text):
        self.out.append(text); self.out_len += len(text)
        if self.out_len > MAX_OUTPUT: raise VMError(f"output limit ({MAX_OUTPUT} characters) reached")

    def run(self):
        if "main" not in self.funcs: raise VMError("no main() function")
        try:
            code = self.call("main", [], 0)
            return {"output": "".join(self.out), "exit_code": int(code or 0), "steps": self.steps, "error": None}
        except VMError as e:
            return {"output": "".join(self.out), "exit_code": None, "steps": self.steps, "error": str(e)}

    def value(self, a, env):
        if a[0] == "'": return ord(decode_escapes(a[1:-1]))
        if a[0] == '"': return a
        if a[0].isdigit() or (a[0] == "-" and len(a) > 1):
            return float(a) if re.search(r"[.eE]", a) else int(a)
        return env.get(a, 0)

    def call(self, name, args, depth):
        if depth > MAX_DEPTH: raise VMError("call depth limit exceeded (runaway recursion?)")
        start, params = self.funcs[name]
        env = dict(zip(params, args)); arrays = {}
        pc = start + 1
        while True:
            self.steps += 1
            if self.steps > self.max_steps:
                raise VMError(f"step limit ({self.max_steps}) reached - the program may contain an infinite loop")
            i = self.code[pc]; k = i[0]; pc += 1
            if k == "label" or k == "module_begin": continue
            if k == "copy": env[i[1]] = self.value(i[2], env)
            elif k == "bin": env[i[1]] = self.binop(i[3], self.value(i[2], env), self.value(i[4], env))
            elif k == "un": env[i[1]] = self.unop(i[2], self.value(i[3], env))
            elif k == "goto": pc = self.labels[(name, i[1])]
            elif k == "if":
                if bool(self.value(i[2], env)) == i[1]: pc = self.labels[(name, i[3])]
            elif k == "array": arrays[i[1]] = [0] * int(i[2])
            elif k == "load":
                idx = self.value(i[3], env); arr = arrays[i[2]]
                if not 0 <= idx < len(arr): raise VMError(f"array index {idx} out of bounds for '{i[2]}[{len(arr)}]'")
                env[i[1]] = arr[idx]
            elif k == "store":
                idx = self.value(i[2], env); arr = arrays[i[1]]
                if not 0 <= idx < len(arr): raise VMError(f"array index {idx} out of bounds for '{i[1]}[{len(arr)}]'")
                arr[idx] = self.value(i[3], env)
            elif k == "call":
                r = self.call(i[2], [self.value(a, env) for a in i[3]], depth + 1)
                if i[1]: env[i[1]] = r
            elif k == "ret": return self.value(i[1], env) if i[1] is not None else 0
            elif k == "printf":
                fmt = decode_escapes(i[1][1:-1])
                self.write(format_printf(fmt, [self.value(a, env) for a in i[2]]))
            elif k == "cout": self.write(_fmt_cout(self.value(i[1], env)))
            elif k == "cout_char": self.write(chr(int(self.value(i[1], env)) & 0xFF))
            elif k == "cout_str": self.write(decode_escapes(i[1][1:-1]))
            elif k == "cout_endl": self.write("\n")
            elif k == "fend": return 0
            else: raise VMError(f"cannot execute {k}")

    @staticmethod
    def binop(op, a, b):
        if op == "ADD": return a + b
        if op == "SUB": return a - b
        if op == "MULT": return a * b
        if op in ("DIV", "IDIV", "MOD") and b == 0: raise VMError("division by zero")
        if op == "DIV": return a / b
        if op == "IDIV": return _c_div(int(a), int(b))
        if op == "MOD": return int(a) - int(b) * _c_div(int(a), int(b))
        if op == "LT": return int(a < b)
        if op == "GT": return int(a > b)
        if op == "LTE": return int(a <= b)
        if op == "GTE": return int(a >= b)
        if op == "EQ": return int(a == b)
        if op == "NOTEQ": return int(a != b)
        raise VMError(f"unknown operator {op}")

    @staticmethod
    def unop(op, a):
        if op == "NEG": return -a
        if op == "NOT": return int(not a)
        if op == "CAST_INT": return int(a)
        if op == "CAST_DOUBLE": return float(a)
        if op == "CAST_BOOL": return int(bool(a))
        raise VMError(f"unknown operator {op}")


def run_tac(lines, max_steps=MAX_STEPS):
    return VM(lines, max_steps).run()
