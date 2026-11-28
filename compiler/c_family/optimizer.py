"""Stage 5 - TAC optimizer that is safe in the presence of loops.

Passes (repeated until nothing changes):
  * constant propagation + folding inside basic blocks (state is dropped at every label,
    so values never leak across a loop's back edge)
  * algebraic simplification (x+0, x*1, ...), constant branch folding
  * unreachable-code and redundant-jump removal, unused-label removal
  * dead temporary / unused-local-variable removal
"""
import math
from . import tac
from .tac import parse, fmt, is_number, is_char, is_name, is_temp

REPORT_KEYS = ("constant_folding", "constant_propagation", "algebraic_simplification", "branch_folding",
               "unreachable_code", "control_flow_cleanup", "dead_code_elimination")


def _num(a):
    if is_char(a):
        body = a[1:-1]
        from .errors import decode_escapes
        return ord(decode_escapes(body))
    f = float(a)
    return int(a) if (a.lstrip("-").isdigit()) else f


def _lit(v):
    if isinstance(v, bool): v = int(v)
    if isinstance(v, float):
        if math.isinf(v) or math.isnan(v): return None
        r = repr(v)
        return r if ("." in r or "e" in r) else r + ".0"
    return str(v)


def _trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def fold_binary(op, a, b):
    x, y = _num(a), _num(b)
    try:
        if op == "ADD": r = x + y
        elif op == "SUB": r = x - y
        elif op == "MULT": r = x * y
        elif op == "DIV":
            if y == 0: return None
            r = x / y
        elif op == "IDIV":
            if y == 0: return None
            r = _trunc_div(int(x), int(y))
        elif op == "MOD":
            if y == 0: return None
            r = int(x) - int(y) * _trunc_div(int(x), int(y))
        elif op == "LT": r = int(x < y)
        elif op == "GT": r = int(x > y)
        elif op == "LTE": r = int(x <= y)
        elif op == "GTE": r = int(x >= y)
        elif op == "EQ": r = int(x == y)
        elif op == "NOTEQ": r = int(x != y)
        else: return None
    except (OverflowError, ValueError):
        return None
    return _lit(r)


def fold_unary(op, a):
    x = _num(a)
    if op == "NEG": return _lit(-x)
    if op == "NOT": return _lit(int(not x))
    if op == "CAST_INT": return _lit(int(x)) if not (isinstance(x, float) and (math.isinf(x) or math.isnan(x))) else None
    if op == "CAST_DOUBLE": return _lit(float(x))
    if op == "CAST_BOOL": return _lit(int(bool(x)))
    return None


def _is_const(a): return is_number(a) or is_char(a)


class Ins(tuple):
    """A parsed instruction that remembers where it came from (uid = index in the original TAC,
    line = source line). Equality is plain tuple equality, so the optimizer logic is unchanged."""
    uid = None
    line = None


def _tag(new, old):
    if new is old: return old
    t = Ins(new); t.uid, t.line = old.uid, old.line
    return t


class Trace:
    """Records every optimization step so the UI can replay it."""
    TITLES = {"constant_propagation": "Constant propagation", "constant_folding": "Constant folding",
              "algebraic_simplification": "Algebraic simplification", "branch_folding": "Branch folding",
              "unreachable_code": "Unreachable code removed", "control_flow_cleanup": "Control-flow cleanup",
              "dead_code_elimination": "Dead code removed"}

    def __init__(self):
        self.events, self.removed, self.changed, self.round = [], {}, {}, 1

    def change(self, old, new, kind):
        if len(self.events) < 600:
            self.events.append({"kind": kind, "title": self.TITLES[kind], "line": old.line, "uid": old.uid,
                                "before": fmt(old), "after": fmt(new), "round": self.round})
        self.changed.setdefault(old.uid, []).append(kind)

    def remove(self, old, kind):
        if len(self.events) < 600:
            self.events.append({"kind": kind, "title": self.TITLES[kind], "line": old.line, "uid": old.uid,
                                "before": fmt(old), "after": None, "round": self.round})
        self.removed[old.uid] = kind


def optimize(lines, src_lines=None):
    """Optimize textual TAC. ``src_lines`` (optional) gives the source line of every TAC line;
    when supplied the report carries a full trace (``report['trace']``) for visualisation."""
    report = {k: 0 for k in REPORT_KEYS}
    trace = Trace()
    ins = []
    for n, x in enumerate(lines):
        t = Ins(parse(x)); t.uid = n; t.line = src_lines[n] if src_lines else None; ins.append(t)
    for rnd in range(12):
        trace.round = rnd + 1
        before = list(ins)
        ins = _local_pass(ins, report, trace)
        ins = _control_flow_pass(ins, report, trace)
        ins = _dead_pass(ins, report, trace)
        if ins == before: break
    alive = {i.uid for i in ins}
    final = {i.uid: fmt(i) for i in ins}
    rows = []
    for n, text in enumerate(lines):
        if n not in alive: status, after, reason = "removed", None, trace.removed.get(n, "dead_code_elimination")
        elif final[n] != text.strip(): status, after, reason = "changed", final[n], (trace.changed.get(n) or ["constant_folding"])[-1]
        else: status, after, reason = "kept", final[n], None
        rows.append({"uid": n, "line": src_lines[n] if src_lines else None, "before": text, "after": after,
                     "status": status, "reason": reason})
    report["trace"] = {"events": trace.events, "rows": rows}
    return [fmt(i) for i in ins], report


def _subst(ins, consts, report):
    """Replace constant-valued names among the *read* operands of ``ins``."""
    k = ins[0]
    def sub(a):
        if is_name(a) and a in consts:
            report["constant_propagation"] += 1; return consts[a]
        return a
    if k == "if": return (k, ins[1], sub(ins[2]), ins[3])
    if k == "ret": return (k, sub(ins[1]) if ins[1] else ins[1])
    if k == "call": return (k, ins[1], ins[2], [sub(a) for a in ins[3]])
    if k == "store": return (k, ins[1], sub(ins[2]), sub(ins[3]))
    if k == "load": return (k, ins[1], ins[2], sub(ins[3]))
    if k == "un": return (k, ins[1], ins[2], sub(ins[3]))
    if k == "bin": return (k, ins[1], sub(ins[2]), ins[3], sub(ins[4]))
    if k == "copy": return (k, ins[1], sub(ins[2]))
    if k == "printf": return (k, ins[1], [sub(a) for a in ins[2]])
    if k in ("cout", "cout_char"): return (k, sub(ins[1]))
    return ins


def _local_pass(ins, report, trace):
    out, consts = [], {}
    for i0 in ins:
        i = i0
        k = i[0]
        if k in ("label", "fbegin", "fend", "module_begin", "module_end"):
            consts = {}; out.append(i); continue
        i = _subst(i, consts, report)
        if i != i0: trace.change(i0, i, "constant_propagation")
        prev = i
        k = i[0]
        if k == "bin":
            _, dst, a, op, b = i
            if _is_const(a) and _is_const(b):
                r = fold_binary(op, a, b)
                if r is not None:
                    report["constant_folding"] += 1; i = ("copy", dst, r); trace.change(_tag(prev, i0), i, "constant_folding")
            if i[0] == "bin":
                simp = None
                if op in ("ADD", "SUB") and b in ("0", "0.0") : simp = a
                elif op == "ADD" and a in ("0", "0.0"): simp = b
                elif op in ("MULT", "IDIV") and b == "1": simp = a
                elif op == "MULT" and a == "1": simp = b
                if simp is not None and not is_char(simp):
                    report["algebraic_simplification"] += 1; i = ("copy", dst, simp); trace.change(_tag(prev, i0), i, "algebraic_simplification")
        elif k == "un" and _is_const(i[3]):
            r = fold_unary(i[2], i[3])
            if r is not None:
                report["constant_folding"] += 1; i = ("copy", i[1], r); trace.change(_tag(prev, i0), i, "constant_folding")
        elif k == "if" and _is_const(i[2]):
            truthy = bool(_num(i[2]))
            report["branch_folding"] += 1
            if truthy == i[1]:
                i = ("goto", i[3]); trace.change(_tag(prev, i0), i, "branch_folding")   # branch always taken
            else:
                trace.remove(_tag(prev, i0), "branch_folding"); continue                 # branch never taken
        d = tac.defines(i)
        if d is not None:
            consts.pop(d, None)
            if i[0] == "copy" and _is_const(i[2]): consts[d] = i[2]
        if i[0] in ("goto", "ret"): consts = {}
        out.append(_tag(i, i0))
    return out


def _control_flow_pass(ins, report, trace):
    out, dead = [], False
    for i in ins:
        k = i[0]
        if k in ("label", "fend", "fbegin", "module_end"): dead = False
        if dead:
            report["unreachable_code"] += 1; trace.remove(i, "unreachable_code"); continue
        out.append(i)
        if k in ("goto", "ret"): dead = True
    # redundant jumps to the very next label(s)
    res = []
    for idx, i in enumerate(out):
        if i[0] == "goto":
            j, hit = idx + 1, False
            while j < len(out) and out[j][0] == "label":
                if out[j][1] == i[1]: hit = True; break
                j += 1
            if hit:
                report["control_flow_cleanup"] += 1; trace.remove(i, "control_flow_cleanup"); continue
        res.append(i)
    targets = {i[1] for i in res if i[0] == "goto"} | {i[3] for i in res if i[0] == "if"}
    final = []
    for i in res:
        if i[0] == "label" and i[1] not in targets:
            report["control_flow_cleanup"] += 1; trace.remove(i, "control_flow_cleanup"); continue
        final.append(i)
    return final


def _functions(ins):
    """Yield (start, end) index ranges, one per function; instructions outside get their own range."""
    ranges, start = [], 0
    for idx, i in enumerate(ins):
        if i[0] == "fbegin": start = idx
        if i[0] == "fend": ranges.append((start, idx + 1))
    return ranges or [(0, len(ins))]


PURE = ("copy", "bin", "un", "load")


def _dead_pass(ins, report, trace):
    keep = [True] * len(ins)
    replace = {}
    for lo, hi in _functions(ins):
        changed = True
        while changed:
            changed = False
            used = set()
            for idx in range(lo, hi):
                if keep[idx]:
                    cur = replace.get(idx, ins[idx])
                    used.update(tac.uses(cur))
            for idx in range(lo, hi):
                if not keep[idx]: continue
                cur = replace.get(idx, ins[idx]); d = tac.defines(cur)
                if d is None or d in used: continue
                if cur[0] in PURE:
                    keep[idx] = False; changed = True; report["dead_code_elimination"] += 1
                    trace.remove(ins[idx], "dead_code_elimination")
                elif cur[0] == "call":
                    replace[idx] = _tag(("call", None, cur[2], cur[3]), ins[idx]); changed = True; report["dead_code_elimination"] += 1
                    trace.change(ins[idx], replace[idx], "dead_code_elimination")
    return [replace.get(i, ins[i]) for i in range(len(ins)) if keep[i]]
