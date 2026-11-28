"""Conservative cross-language translation for PolyCompile's shared teaching subset.

This module intentionally translates only statements it can recognize safely:
scalar declarations/assignments and basic print statements with arithmetic expressions.
Unsupported constructs are reported per target rather than silently rewritten.
"""
from __future__ import annotations
import ast
import re

LANGUAGES = ("python", "c", "cpp", "java", "javascript")
TYPE_MAP = {
    "int": "int", "float": "float", "double": "float", "short": "int",
    "long": "int", "char": "string", "String": "string", "string": "string",
    "bool": "bool", "boolean": "bool", "let": "unknown", "const": "unknown",
    "var": "unknown",
}
TYPE_OUT = {
    "python": {"int": "", "float": "", "string": "", "bool": ""},
    "c": {"int": "int", "float": "double", "string": "const char*", "bool": "int"},
    "cpp": {"int": "int", "float": "double", "string": "std::string", "bool": "bool"},
    "java": {"int": "int", "float": "double", "string": "String", "bool": "boolean"},
    "javascript": {"int": "let", "float": "let", "string": "let", "bool": "let"},
}

def _strip_outer(line: str) -> str:
    line = re.sub(r"//.*$|#(?!include).*?$", "", line).strip()
    return line.rstrip(";").strip()

def _expr_to_python(expr: str) -> str:
    expr = expr.strip()
    expr = expr.replace("&&", " and ").replace("||", " or ")
    expr = re.sub(r"\btrue\b", "True", expr)
    expr = re.sub(r"\bfalse\b", "False", expr)
    expr = re.sub(r"\bnull\b", "None", expr)
    expr = re.sub(r"\btrue\b", "True", expr, flags=re.I)
    expr = re.sub(r"\bfalse\b", "False", expr, flags=re.I)
    tree = ast.parse(expr, mode="eval")
    allowed = (ast.Expression, ast.Constant, ast.Name, ast.BinOp, ast.UnaryOp,
               ast.BoolOp, ast.Compare, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd, ast.Not,
               ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Load)
    if any(not isinstance(n, allowed) for n in ast.walk(tree)):
        raise ValueError("expression uses an unsupported construct")
    return expr

def _parse_source(source: str, language: str):
    statements, issues = [], []
    for line_no, raw in enumerate(source.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#include", "import ", "using ", "package ", "//", "/*", "*")):
            continue
        if line in ("{", "}", "};") or re.match(r"^(public|private|static|void|int)\s+(class|main)\b", line):
            continue
        if re.match(r"^(return\s+0|return;?)$", line):
            continue
        line = _strip_outer(line)
        if not line:
            continue
        # Python and JS print calls; Java and C/C++ print calls.
        m = re.match(r"^(?:print|console\.log|System\.out\.println)\s*\((.*)\)$", line)
        if m:
            args = m.group(1).strip()
            try:
                _expr_to_python(args)
                statements.append({"kind": "print", "expr": args, "line": line_no})
            except Exception:
                issues.append({"line": line_no, "message": "Print expression is outside the supported subset."})
            continue
        m = re.match(r"^printf\s*\(\s*(['\"].*?['\"])\s*(?:,\s*(.*))?\)$", line)
        if m:
            expr = (m.group(2) or m.group(1)).strip()
            # The common teaching case printf("%d", variable/expression).
            if m.group(2):
                try:
                    _expr_to_python(expr)
                    statements.append({"kind": "print", "expr": expr, "line": line_no})
                except Exception:
                    issues.append({"line": line_no, "message": "printf arguments are outside the supported subset."})
            else:
                statements.append({"kind": "print", "expr": m.group(1), "line": line_no, "literal": True})
            continue
        if "cout" in line and "<<" in line:
            parts = [part.strip() for part in line.split("<<")[1:] if part.strip() and part.strip() != "endl"]
            expr = parts[0] if len(parts) == 1 else " + ".join(parts)
            try:
                _expr_to_python(expr)
                statements.append({"kind": "print", "expr": expr, "line": line_no})
            except Exception:
                issues.append({"line": line_no, "message": "cout expression is outside the supported subset."})
            continue
        m = re.match(r"^(?:(int|float|double|short|long|char|bool|boolean|String|string|let|const|var)\s+)?([A-Za-z_$]\w*)\s*=\s*(.+)$", line)
        if m:
            typ, name, expr = m.groups()
            try:
                expr = _expr_to_python(expr)
                statements.append({"kind": "assign", "name": name, "type": TYPE_MAP.get(typ, "unknown") if typ else "unknown",
                                   "declared": bool(typ), "expr": expr, "line": line_no})
            except Exception:
                issues.append({"line": line_no, "message": "Assignment expression is outside the supported subset."})
            continue
        # Do not treat structural braces / loop headers as an error; mark other statements.
        if re.match(r"^(if|else|while|for|do|class|public|private|static|void)\b", line):
            issues.append({"line": line_no, "message": "Control-flow/function construct is not yet translated by the shared subset translator."})
        elif line not in ("pass",):
            issues.append({"line": line_no, "message": f"Statement is not in the shared translation subset: {line[:90]}"})
    return statements, issues

def _render_expr(expr: str, language: str) -> str:
    expr = expr.replace(" and ", " && ").replace(" or ", " || ")
    if language in ("c", "cpp", "java", "javascript"):
        expr = re.sub(r"\bTrue\b", "true", expr)
        expr = re.sub(r"\bFalse\b", "false", expr)
        expr = re.sub(r"\bNone\b", "null", expr)
    return expr

def _infer_type(expr: str) -> str:
    try:
        node = ast.parse(expr, mode="eval").body
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str): return "string"
            if isinstance(node.value, float): return "float"
            if isinstance(node.value, bool): return "bool"
        if any(isinstance(n, (ast.Div, ast.FloorDiv)) for n in ast.walk(node)): return "float"
    except Exception:
        pass
    return "int"


def _render(statements, language):
    lines = []
    if language == "python":
        for s in statements:
            if s["kind"] == "assign": lines.append(f'{s["name"]} = {s["expr"]}')
            else: lines.append(f'print({s["expr"]})')
        return "\n".join(lines) + ("\n" if lines else "")
    if language == "c":
        lines = ["#include <stdio.h>", "", "int main(void) {"]
        declared_names = set()
        for s in statements:
            if s["kind"] == "assign":
                typ = TYPE_OUT[language].get(s["type"], "") if s["declared"] else TYPE_OUT[language].get(_infer_type(s["expr"]), "int")
                prefix = (typ + " ") if s["name"] not in declared_names else ""
                declared_names.add(s["name"])
                lines.append(f'    {prefix}{s["name"]} = {_render_expr(s["expr"], language)};')
            else:
                if s.get("literal") or _infer_type(s["expr"]) == "string":
                    lines.append(f'    printf("%s\\n", {_render_expr(s["expr"], language)});')
                else:
                    lines.append(f'    printf("%g\\n", (double)({_render_expr(s["expr"], language)}));')
        lines += ["    return 0;", "}"]
        return "\n".join(lines) + "\n"
    if language == "cpp":
        lines = ["#include <iostream>", "#include <string>", "using namespace std;", "", "int main() {"]
        declared_names = set()
        for s in statements:
            if s["kind"] == "assign":
                typ = TYPE_OUT[language].get(s["type"], "auto") if s["declared"] else "auto"
                prefix = (typ + " ") if s["name"] not in declared_names else ""
                declared_names.add(s["name"])
                lines.append(f'    {prefix}{s["name"]} = {_render_expr(s["expr"], language)};')
            else: lines.append(f'    cout << {_render_expr(s["expr"], language)} << endl;')
        lines += ["    return 0;", "}"]
        return "\n".join(lines) + "\n"
    if language == "java":
        lines = ["public class Main {", "    public static void main(String[] args) {"]
        declared_names = set()
        for s in statements:
            if s["kind"] == "assign":
                typ = TYPE_OUT[language].get(s["type"], "var") if s["declared"] else "var"
                prefix = (typ + " ") if s["name"] not in declared_names else ""
                declared_names.add(s["name"])
                lines.append(f'        {prefix}{s["name"]} = {_render_expr(s["expr"], language)};')
            else: lines.append(f'        System.out.println({_render_expr(s["expr"], language)});')
        lines += ["    }", "}"]
        return "\n".join(lines) + "\n"
    lines = []
    declared_names = set()
    for s in statements:
        if s["kind"] == "assign":
            prefix = "let " if s["name"] not in declared_names else ""
            declared_names.add(s["name"])
            lines.append(f'{prefix}{s["name"]} = {_render_expr(s["expr"], language)};')
        else: lines.append(f'console.log({_render_expr(s["expr"], language)});')
    return "\n".join(lines) + ("\n" if lines else "")

def translate_all(source: str, source_language: str):
    statements, parse_issues = _parse_source(source, source_language)
    results = {}
    for target in LANGUAGES:
        generated = _render(statements, target)
        issues = list(parse_issues)
        results[target] = {
            "language": target,
            "status": "success" if generated and not issues else ("partial" if generated else "unsupported"),
            "code": generated,
            "translated_statements": len(statements),
            "issues": issues,
            "note": "Conservative shared-subset translation; unsupported source constructs are listed and are not silently converted."
        }
    return {"source_language": source_language, "supported_subset": ["scalar variable declarations", "assignments", "basic arithmetic/boolean expressions", "basic print statements"],
            "statement_count": len(statements), "translations": results}
