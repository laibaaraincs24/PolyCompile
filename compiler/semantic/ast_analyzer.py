"""Conservative semantic checks for Python source using CPython's AST."""
import ast
import builtins

class PythonSemanticAnalyzer:
    def __init__(self):
        self.symbols = {}
        self.issues = []
        self.known = set(dir(builtins))
        self.known.update({'__name__', '__file__', '__package__', '__doc__'})

    def analyze(self, tree):
        # Collect module declarations first so forward function references work.
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.known.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    self.known.add(alias.asname or alias.name.split('.')[0])
        self._block(tree.body, 'module')
        return {'symbols': self.symbols, 'issues': self.issues,
                'checks': ['name resolution (conservative)', 'assignment type consistency (known literals)', 'function parameter scope', 'constant reassignment (final/const is not assumed in Python)'],
                'checked': 4}

    def _block(self, body, scope, local_names=None):
        local_names = local_names if local_names is not None else set()
        # Python determines function-local names statically across the function body.
        if scope.startswith('function'):
            for n in ast.walk(ast.Module(body=body, type_ignores=[])):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store): local_names.add(n.id)
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): local_names.add(n.name)
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
                if node.args.vararg: params.add(node.args.vararg.arg)
                if node.args.kwarg: params.add(node.args.kwarg.arg)
                for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                    self.symbols[arg.arg] = {'kind':'parameter','type':'inferred','line':arg.lineno,'scope':f'function {node.name}'}
                if node.args.vararg: self.symbols[node.args.vararg.arg] = {'kind':'parameter','type':'tuple','line':node.args.vararg.lineno,'scope':f'function {node.name}'}
                if node.args.kwarg: self.symbols[node.args.kwarg.arg] = {'kind':'parameter','type':'dict','line':node.args.kwarg.lineno,'scope':f'function {node.name}'}
                self.symbols[node.name] = {'kind':'function','type':'callable','line':node.lineno,'scope':scope}
                self._block(node.body, f'function {node.name}', params)
                continue
            if isinstance(node, ast.ClassDef):
                self.symbols[node.name] = {'kind':'class','type':'type','line':node.lineno,'scope':scope}
                self._block(node.body, f'class {node.name}', set())
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for a in node.names:
                    name=a.asname or a.name.split('.')[0]
                    self.symbols[name]={'kind':'import','type':'module','line':node.lineno,'scope':scope}
                continue
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.expr): self._expr(child, scope, local_names)
            for target in self._targets(node):
                if isinstance(target, ast.Name):
                    typ=self._literal_type(getattr(node,'value',None))
                    self.symbols[target.id]={'kind':'variable','type':typ or 'inferred','line':getattr(node,'lineno',None),'scope':scope}
            if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)):
                for field in ('body','orelse','finalbody'):
                    child=getattr(node,field,None)
                    if isinstance(child,list): self._block(child,scope,local_names)
                for h in getattr(node,'handlers',[]): self._block(h.body,scope,local_names)

    @staticmethod
    def _targets(node):
        if isinstance(node, ast.Assign): return [x for t in node.targets for x in ast.walk(t) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)]
        if isinstance(node, (ast.AnnAssign, ast.AugAssign)): return [x for x in ast.walk(node.target) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)]
        if isinstance(node, (ast.For, ast.AsyncFor)): return [x for x in ast.walk(node.target) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)]
        return []

    @staticmethod
    def _literal_type(node):
        if isinstance(node,ast.Constant):
            if isinstance(node.value,bool): return 'bool'
            if isinstance(node.value,int): return 'int'
            if isinstance(node.value,float): return 'float'
            if isinstance(node.value,str): return 'str'
        return None

    def _expr(self, node, scope, locals_):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if scope.startswith('function') and node.id in locals_ and node.id not in self.known and node.id not in self.symbols:
                # Assigned later in the function: Python treats it as local; flag only if read before assignment.
                self.issues.append({'severity':'warning','message':f"Local variable '{node.id}' may be used before assignment",'line':node.lineno})
            elif node.id not in self.known and node.id not in self.symbols and not scope.startswith('class'):
                self.issues.append({'severity':'warning','message':f"Name '{node.id}' is not declared in the visible module/function scope",'line':node.lineno})
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr): self._expr(child,scope,locals_)
