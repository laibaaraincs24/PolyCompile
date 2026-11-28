"""Conservative, explainable AST optimizer for a safe Python subset.

Implements constant folding, straight-line constant propagation, removal of unused pure local
assignments inside functions, folding of constant ``if``/``while`` conditions and removal of
unreachable statements after return/raise/break/continue. Every step is recorded in
``report['events']`` (kind, source line, before/after text) so the UI can replay it.
"""
import ast
import copy
import operator

_TITLES = {"constant_folding": "Constant folding", "constant_propagation": "Constant propagation",
           "dead_code_elimination": "Dead assignment removed", "branch_folding": "Branch folded",
           "unreachable_code": "Unreachable code removed"}


def _text(node):
    try: return ast.unparse(node)
    except Exception: return type(node).__name__


def _first_line(node):
    return _text(node).splitlines()[0] if node is not None else ""


def _ev(report, kind, line, before, after):
    events = report.setdefault("events", [])
    if len(events) < 600:
        events.append({"kind": kind, "title": _TITLES[kind], "line": line, "before": before, "after": after})


def _record_removed(stmts, report, kind):
    """Log every statement (at any depth) that disappears together with a dropped block."""
    for top in stmts:
        for n in ast.walk(top):
            if isinstance(n, ast.stmt):
                _ev(report, kind, getattr(n, "lineno", None), _first_line(n), None)

_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}
_CMPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
         ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}


class _Folder(ast.NodeTransformer):
    def __init__(self, report): self.report = report

    def visit_BinOp(self, node):
        self.generic_visit(node)
        fn = _BINOPS.get(type(node.op))
        if fn and isinstance(node.left, ast.Constant) and isinstance(node.right, ast.Constant):
            try:
                value = fn(node.left.value, node.right.value)
                if isinstance(value, (int, float, str, bool)) and not isinstance(value, complex):
                    self.report['constant_folding'] += 1
                    _ev(self.report, 'constant_folding', getattr(node, 'lineno', None), _text(node), repr(value))
                    return ast.copy_location(ast.Constant(value=value), node)
            except (ArithmeticError, TypeError, ValueError, OverflowError): pass
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        fn = _UNARY.get(type(node.op))
        if fn and isinstance(node.operand, ast.Constant):
            try:
                value = fn(node.operand.value)
                self.report['constant_folding'] += 1
                _ev(self.report, 'constant_folding', getattr(node, 'lineno', None), _text(node), repr(value))
                return ast.copy_location(ast.Constant(value=value), node)
            except (ArithmeticError, TypeError, ValueError): pass
        return node

    def visit_Compare(self, node):
        self.generic_visit(node)
        if len(node.ops) == 1 and type(node.ops[0]) in _CMPS and isinstance(node.left, ast.Constant) and isinstance(node.comparators[0], ast.Constant):
            try:
                value = _CMPS[type(node.ops[0])](node.left.value, node.comparators[0].value)
                self.report['constant_folding'] += 1
                _ev(self.report, 'constant_folding', getattr(node, 'lineno', None), _text(node), repr(value))
                return ast.copy_location(ast.Constant(value=value), node)
            except (TypeError, ValueError): pass
        return node


class _Substitute(ast.NodeTransformer):
    def __init__(self, values, report): self.values, self.report = values, report
    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in self.values:
            self.report['constant_propagation'] += 1
            _ev(self.report, 'constant_propagation', getattr(node, 'lineno', None), node.id, repr(self.values[node.id]))
            return ast.copy_location(ast.Constant(value=self.values[node.id]), node)
        return node


def _pure(node):
    return isinstance(node, (ast.Constant, ast.Name)) or (isinstance(node, (ast.Tuple, ast.List)) and all(isinstance(x, ast.Constant) for x in node.elts))


def _has_call(node):
    return any(isinstance(n, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)) for n in ast.walk(node))


def _optimize_block(body, report, allow_dce=False, nested=False):
    values = {}
    transformed = []
    for statement in body:
        # Do not propagate through control flow, definitions, or side effects.
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name):
            statement.value = _Substitute(values, report).visit(statement.value)
            statement.value = _Folder(report).visit(statement.value)
            name = statement.targets[0].id
            if isinstance(statement.value, ast.Constant): values[name] = statement.value.value
            else: values.pop(name, None)
            if _has_call(statement.value): values.clear()      # a call may rebind globals: forget known values
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.value is not None:
            statement.value = _Substitute(values, report).visit(statement.value)
            statement.value = _Folder(report).visit(statement.value)
            if isinstance(statement.value, ast.Constant): values[statement.target.id] = statement.value.value
            else: values.pop(statement.target.id, None)
        else:
            values.clear()
            statement = _Folder(report).visit(statement)
            # --- constant conditions: keep only the branch that can run ------------------
            if isinstance(statement, ast.If) and isinstance(statement.test, ast.Constant):
                truthy = bool(statement.test.value)
                chosen, dropped = (statement.body, statement.orelse) if truthy else (statement.orelse, statement.body)
                report['branch_folding'] = report.get('branch_folding', 0) + 1
                _ev(report, 'branch_folding', statement.lineno, f"if {_text(statement.test)}:",
                    "always runs the if-body" if truthy else "never runs the if-body")
                _record_removed(dropped, report, 'branch_folding')
                transformed.extend(_optimize_block(chosen, report, allow_dce, True))
                continue
            if isinstance(statement, ast.While) and isinstance(statement.test, ast.Constant) and not statement.test.value:
                report['branch_folding'] = report.get('branch_folding', 0) + 1
                _ev(report, 'branch_folding', statement.lineno, f"while {_text(statement.test)}:", "loop never runs")
                _record_removed(statement.body, report, 'branch_folding')
                transformed.extend(_optimize_block(statement.orelse, report, allow_dce, True))
                continue
            if isinstance(statement, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)):
                for field in ('body', 'orelse', 'finalbody'):
                    child = getattr(statement, field, None)
                    if isinstance(child, list): setattr(statement, field, _optimize_block(child, report, allow_dce, True))
                for handler in getattr(statement, 'handlers', []): handler.body = _optimize_block(handler.body, report, allow_dce, True)
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                statement.body = _optimize_block(statement.body, report, True, True)
            transformed.append(statement)
            values.clear()
            continue
        transformed.append(statement)

    # --- unreachable statements after return / raise / break / continue ------------------
    for idx, statement in enumerate(transformed):
        if isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue)) and idx + 1 < len(transformed):
            dropped = transformed[idx + 1:]
            report['unreachable_code'] = report.get('unreachable_code', 0) + len(dropped)
            for d in dropped:
                _ev(report, 'unreachable_code', getattr(d, 'lineno', None), _first_line(d), None)
                _record_removed(list(ast.iter_child_nodes(d)), report, 'unreachable_code')
            transformed = transformed[:idx + 1]
            break

    if allow_dce:
        live = set()
        kept = []
        for statement in reversed(transformed):
            if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name) and _pure(statement.value):
                name = statement.targets[0].id
                if name not in live:
                    report['dead_code_elimination'] += 1
                    _ev(report, 'dead_code_elimination', statement.lineno, _text(statement), None)
                    continue
                live.discard(name)
                live.update(n.id for n in ast.walk(statement.value) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))
            else:
                live.update(n.id for n in ast.walk(statement) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))
                for n in ast.walk(statement):
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store): live.discard(n.id)
            kept.append(statement)
        transformed = list(reversed(kept))
    if nested and not transformed and body:
        # never leave an empty block (invalid Python): the removed code is replaced by `pass`
        filler = ast.Pass(); ast.copy_location(filler, body[0]); transformed = [filler]
    return transformed


def optimize_python(tree):
    tree = copy.deepcopy(tree)          # the caller keeps the untouched original tree for before/after views
    report = {'constant_folding': 0, 'constant_propagation': 0, 'dead_code_elimination': 0,
              'branch_folding': 0, 'unreachable_code': 0, 'instructions_removed': 0, 'events': []}
    optimized = ast.Module(body=_optimize_block(list(tree.body), report, False), type_ignores=[])
    ast.fix_missing_locations(optimized)
    report['instructions_removed'] = report['dead_code_elimination']
    return optimized, report
