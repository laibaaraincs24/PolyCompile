"""Build the "your source code before / after optimization" model shown by the web UI.

Two builders share one output format:

* ``python_source_view``  - exact, AST based: every original statement is looked up in the optimized AST.
* ``tac_source_view``     - C/C++ subset: every TAC instruction remembers its source line, so the
                            optimizer trace tells which lines vanished or were simplified.

Output::

    {"mode": ..., "lines": [{"no", "text", "status", "new_text", "reason", "reason_title", "explain",
                             "changes": [{"kind", "before", "after", "event"}], "cont": bool}],
     "stats": {...}, "survivors": [line numbers], "removed_lines": [...], "events": [...]}

``status`` is one of: blank, comment, structure (code without executable effect, e.g. braces),
kept, modified, removed.
"""
import ast
import difflib
import re

REMOVAL_KINDS = ("dead_code_elimination", "branch_folding", "unreachable_code", "control_flow_cleanup")
TITLES = {
    "constant_folding": "Constant folding", "constant_propagation": "Constant propagation",
    "algebraic_simplification": "Algebraic simplification", "branch_folding": "Branch folding",
    "unreachable_code": "Unreachable code", "control_flow_cleanup": "Control-flow cleanup",
    "dead_code_elimination": "Dead code",
}
EXPLAIN = {
    "dead_code_elimination": "The value computed here is never used afterwards, so the compiler deletes it.",
    "branch_folding": "The condition is a constant, so only the branch that can really run is kept.",
    "unreachable_code": "This code can never execute (it follows return / break / continue / a constant-false branch).",
    "control_flow_cleanup": "A jump or label that no longer does anything was cleaned up.",
    "constant_folding": "An expression made only of constants was calculated at compile time.",
    "constant_propagation": "A variable with a known constant value was replaced by that value.",
    "algebraic_simplification": "An identity such as x + 0 or x * 1 was simplified.",
}


def _classify_plain(text):
    s = text.strip()
    if not s: return "blank"
    if s.startswith("#") and not s.startswith("#include") and not s.startswith("#define"): return "comment"
    if s.startswith("//") or (s.startswith("/*") and s.endswith("*/")) or s.startswith("*"): return "comment"
    return "structure"


def _stats(lines):
    total = len(lines)
    code = [l for l in lines if l["status"] in ("structure", "kept", "modified", "removed")]
    removed = [l for l in code if l["status"] == "removed"]
    modified = [l for l in code if l["status"] == "modified"]
    kept = [l for l in code if l["status"] == "kept"]
    executable = len(kept) + len(modified) + len(removed)
    surviving = [l["no"] for l in code if l["status"] != "removed"]
    return {
        "total_lines": total,
        "blank_or_comment_lines": sum(1 for l in lines if l["status"] in ("blank", "comment")),
        "code_lines_before": len(code),
        "code_lines_after": len(code) - len(removed),
        "executable_lines_before": executable,
        "executable_lines_after": executable - len(removed),
        "removed_lines": len(removed), "modified_lines": len(modified), "unchanged_lines": len(kept),
        "reduction_percent": round(100 * len(removed) / executable) if executable else 0,
        "surviving_lines": surviving,
        "removed_line_numbers": [l["no"] for l in removed],
        "modified_line_numbers": [l["no"] for l in modified],
    }


# ---------------------------------------------------------------------------------------------
# Python (AST based)
# ---------------------------------------------------------------------------------------------
def _sig(node):
    try: text = ast.unparse(node)
    except Exception: return type(node).__name__
    return text.splitlines()[0] if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.FunctionDef,
                                                      ast.AsyncFunctionDef, ast.ClassDef, ast.With, ast.AsyncWith,
                                                      ast.Try)) else text


def _by_line(tree):
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.stmt) and getattr(n, "lineno", None):
            out.setdefault(n.lineno, []).append(n)
    return out


def python_source_view(source, original_tree, optimized_tree, events):
    src_lines = source.splitlines()
    orig, opt = _by_line(original_tree), _by_line(optimized_tree)
    events = [dict(e, id=i + 1) for i, e in enumerate(events or [])]
    by_event_line = {}
    for e in events: by_event_line.setdefault(e["line"], []).append(e)

    lines = []
    for i, text in enumerate(src_lines, 1):
        lines.append({"no": i, "text": text, "status": _classify_plain(text), "new_text": None, "reason": None,
                      "reason_title": None, "explain": None, "changes": [], "cont": False})
    owner_span = {}                       # line -> (start, end) of the statement that owns it
    for ln, nodes in orig.items():
        if ln > len(lines): continue
        row = lines[ln - 1]
        before = [_sig(n) for n in nodes]
        if ln not in opt:
            row["status"] = "removed"
            evs = [e for e in by_event_line.get(ln, []) if e["kind"] in REMOVAL_KINDS]
            kind = evs[0]["kind"] if evs else "dead_code_elimination"
            row["reason"], row["reason_title"], row["explain"] = kind, TITLES[kind], EXPLAIN[kind]
        else:
            after = [_sig(n) for n in opt[ln]]
            if after != before:
                row["status"] = "modified"; row["new_text"] = "; ".join(after)
                kinds = [e["kind"] for e in by_event_line.get(ln, []) if e["after"] is not None] or ["constant_folding"]
                row["reason"] = kinds[0]; row["reason_title"] = " + ".join(dict.fromkeys(TITLES[k] for k in kinds))
                row["explain"] = EXPLAIN[kinds[0]]
            else:
                row["status"] = "kept"
        row["changes"] = [{"kind": e["kind"], "title": e["title"], "before": e["before"], "after": e["after"], "event": e["id"]}
                          for e in by_event_line.get(ln, [])]
        for n in nodes:
            end = getattr(n, "end_lineno", ln) if not isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.FunctionDef,
                                                                       ast.AsyncFunctionDef, ast.ClassDef, ast.With,
                                                                       ast.AsyncWith, ast.Try)) else ln
            owner_span[ln] = max(end, owner_span.get(ln, ln))
    # continuation lines of multi-line simple statements follow their owner
    for ln, end in owner_span.items():
        for extra in range(ln + 1, min(end, len(lines)) + 1):
            if lines[extra - 1]["status"] in ("blank", "comment") or extra in orig: continue
            lines[extra - 1].update(status=lines[ln - 1]["status"], reason=lines[ln - 1]["reason"],
                                    reason_title=lines[ln - 1]["reason_title"], cont=True)
    # unowned code lines (else:, except:, finally:) inside a removed statement disappear with it
    for ln, nodes in orig.items():
        if ln in opt: continue
        for n in nodes:
            end = getattr(n, "end_lineno", ln)
            for extra in range(ln, min(end, len(lines)) + 1):
                row = lines[extra - 1]
                if row["status"] == "structure":
                    row.update(status="removed", reason=lines[ln - 1]["reason"], reason_title=lines[ln - 1]["reason_title"],
                               explain="This line belonged to a statement that was removed.", cont=True)
    return {"mode": "python-ast", "lines": lines, "stats": _stats(lines), "events": events}


def python_ir_diff(before, after):
    """Row-by-row diff of two instruction lists (used for Python, whose optimizer works on the AST)."""
    rows = []
    sm = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        if tag == "equal":
            rows += [{"before": x, "after": x, "status": "kept", "reason": None, "line": None} for x in before[a0:a1]]
        elif tag == "delete":
            rows += [{"before": x, "after": None, "status": "removed", "reason": "optimized_away", "line": None} for x in before[a0:a1]]
        elif tag == "insert":
            rows += [{"before": None, "after": x, "status": "added", "reason": "optimized_form", "line": None} for x in after[b0:b1]]
        else:
            n = min(a1 - a0, b1 - b0)
            for k in range(n):
                rows.append({"before": before[a0 + k], "after": after[b0 + k], "status": "changed", "reason": "simplified", "line": None})
            for x in before[a0 + n:a1]:
                rows.append({"before": x, "after": None, "status": "removed", "reason": "optimized_away", "line": None})
            for x in after[b0 + n:b1]:
                rows.append({"before": None, "after": x, "status": "added", "reason": "optimized_form", "line": None})
    return rows


# ---------------------------------------------------------------------------------------------
# C / C++ subset (TAC with source-line tracking)
# ---------------------------------------------------------------------------------------------
_FRAME = re.compile(r"^(MODULE_BEGIN|MODULE_END|FUNCTION_BEGIN|FUNCTION_END)\b")
_LABEL = re.compile(r"^[A-Za-z_]\w*:$")


def tac_source_view(source, trace):
    src_lines = source.splitlines()
    rows = trace["rows"]
    events = [dict(e, id=i + 1) for i, e in enumerate(trace["events"])]
    by_line = {}
    for r in rows:
        if r["line"] is not None: by_line.setdefault(r["line"], []).append(r)
    ev_by_line = {}
    for e in events:
        if e["line"] is not None: ev_by_line.setdefault(e["line"], []).append(e)

    lines = []
    for i, text in enumerate(src_lines, 1):
        row = {"no": i, "text": text, "status": _classify_plain(text), "new_text": None, "reason": None,
               "reason_title": None, "explain": None, "changes": [], "cont": False, "ir_before": [], "ir_after": []}
        if text.strip().startswith("//") or text.strip().startswith("/*"): row["status"] = "comment"
        rs = by_line.get(i, [])
        if rs:
            shown = [r for r in rs if not _LABEL.match(r["before"]) and not _FRAME.match(r["before"])]
            row["ir_before"] = [r["before"] for r in shown]
            row["ir_after"] = [r["after"] for r in shown if r["after"]]
            core = [r for r in rs if not _LABEL.match(r["before"]) and not r["before"].startswith("GOTO ")]
            real = [r for r in rs if not _LABEL.match(r["before"])]
            if row["status"] in ("structure", "kept"):
                if not real:
                    row["status"] = "structure"
                else:
                    judge = core or real
                    gone = [r for r in judge if r["status"] == "removed"]
                    changed = [r for r in judge if r["status"] == "changed"]
                    if len(gone) == len(judge) and not any(_FRAME.match(r["before"]) for r in judge):
                        row["status"] = "removed"
                        kind = gone[0]["reason"] or "dead_code_elimination"
                        row.update(reason=kind, reason_title=TITLES[kind], explain=EXPLAIN[kind])
                    elif gone or changed:
                        row["status"] = "modified"
                        kinds = [r["reason"] for r in (changed or gone) if r["reason"]]
                        kind = kinds[0] if kinds else "constant_folding"
                        row.update(reason=kind, reason_title=" + ".join(dict.fromkeys(TITLES[r["reason"]] for r in (changed or gone) if r["reason"])) or TITLES[kind],
                                   explain=EXPLAIN[kind])
                    else:
                        row["status"] = "kept"
        row["changes"] = [{"kind": e["kind"], "title": e["title"], "before": e["before"], "after": e["after"], "event": e["id"]}
                          for e in ev_by_line.get(i, []) if not _LABEL.match(e["before"])]
        lines.append(row)
    return {"mode": "tac-lines", "lines": lines, "stats": _stats(lines), "events": events}
