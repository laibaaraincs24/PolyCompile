import json
"""Six-stage educational analysis with a distinct frontend for each language.

Python uses CPython's tokenizer and AST. C/C++/Java/JavaScript syntax is
validated by their native toolchains; their outline is explicitly not claimed
as a complete compiler AST.
"""
import ast
from collections import Counter
from compiler.frontends import FRONTENDS
from compiler.optimization.python_optimizer import optimize_python
from compiler.semantic.ast_analyzer import PythonSemanticAnalyzer
from compiler.codegen import TargetCodeGenerator, generate_native_target
from compiler.c_family import compile_c_family, Unsupported
from compiler.translation import translate_all
from compiler.optimization.source_view import python_source_view, python_ir_diff, tac_source_view

LANGUAGES = {"python", "c", "cpp", "java", "javascript"}


def _ast_json(node, depth=0, max_depth=14):
    if depth > max_depth:
        return {"kind": type(node).__name__, "truncated": True}
    if isinstance(node, ast.AST):
        result={"node_type":type(node).__name__}
        for field, value in ast.iter_fields(node):
            if isinstance(value, ast.AST): result[field]=_ast_json(value,depth+1,max_depth)
            elif isinstance(value,list): result[field]=[_ast_json(x,depth+1,max_depth) if isinstance(x,ast.AST) else x for x in value[:200]]
            elif isinstance(value,(str,int,float,bool)) or value is None: result[field]=value
        if hasattr(node,"lineno"): result["line"]=node.lineno
        if hasattr(node,"col_offset"): result["column"]=node.col_offset+1
        return result
    return str(node)


def _tree_view(value, key="Module"):
    """Build a compact, source-aware tree model; omit bulky compiler metadata."""
    if isinstance(value, dict):
        name=str(value.get("name") or value.get("node_type") or value.get("kind") or key)
        children=value.get("children")
        if children is None:
            children=[{"name": k, "detail": str(v), "children": []} for k,v in value.items()
                      if k not in ("line","column","name","node_type","kind") and v is not None]
        return {"name":name,"detail":value.get("detail"),"line":value.get("line"),
                "column":value.get("column"),"children":[_tree_view(x) for x in children if isinstance(x,(dict,list))]}
    if isinstance(value,list):
        return {"name":key,"children":[_tree_view(x) for x in value if isinstance(x,(dict,list))]}
    return {"name":key,"detail":str(value),"children":[]}


_PY_OPS = {"Add": "+", "Sub": "-", "Mult": "*", "Div": "/", "FloorDiv": "//", "Mod": "%", "Pow": "**",
           "MatMult": "@", "LShift": "<<", "RShift": ">>", "BitOr": "|", "BitXor": "^", "BitAnd": "&",
           "And": "and", "Or": "or", "Not": "not", "USub": "-", "UAdd": "+", "Invert": "~",
           "Eq": "==", "NotEq": "!=", "Lt": "<", "LtE": "<=", "Gt": ">", "GtE": ">=",
           "Is": "is", "IsNot": "is not", "In": "in", "NotIn": "not in"}
_PY_SKIP_FIELDS = {"ctx", "type_comment", "type_ignores", "kind", "lineno", "col_offset", "line", "column"}
_PY_LABEL_FIELDS = ("name", "id", "arg", "attr", "module")


def _py_op(value):
    if isinstance(value, dict):
        return _PY_OPS.get(value.get("node_type"), value.get("node_type", "?"))
    return str(value)


def _python_tree_view(node, field=None):
    """Readable Python AST: operators are folded into their node, Load/Store
    contexts are dropped and list fields are shown as labelled groups."""
    if not isinstance(node, dict) or "node_type" not in node:
        return {"name": str(node), "children": []}
    kind = node["node_type"]
    label = None
    detail = []
    if kind == "Constant":
        label = repr(node.get("value"))
    elif kind in ("BinOp", "UnaryOp", "BoolOp", "AugAssign"):
        label = _py_op(node.get("op"))
        if kind == "AugAssign":
            label += "="
    elif kind == "Compare":
        label = " ".join(_py_op(o) for o in node.get("ops", []))
    elif kind == "Call" and isinstance(node.get("func"), dict) and node["func"].get("node_type") in ("Name", "Attribute"):
        fn = node["func"]
        label = fn.get("id") or fn.get("attr")
    else:
        for key in _PY_LABEL_FIELDS:
            if isinstance(node.get(key), str):
                label = node[key]
                break
    child_fields = []
    for key, value in node.items():
        if key in _PY_SKIP_FIELDS or key in ("node_type", "op", "ops"):
            continue
        if kind == "Call" and key == "func" and label:
            continue
        if isinstance(value, dict) and "node_type" in value:
            if value["node_type"] in ("Load", "Store", "Del"):
                continue
            child_fields.append((key, [value]))
        elif isinstance(value, list):
            items = [x for x in value if isinstance(x, dict) and "node_type" in x]
            if items:
                child_fields.append((key, items))
        elif value is not None and key not in _PY_LABEL_FIELDS and not (kind == "Constant" and key == "value"):
            detail.append(f"{key} = {value}")
    children = []
    titles = {"test": "Condition", "body": "Body", "orelse": "Else", "finalbody": "Finally", "handlers": "Handlers"}
    for key, items in child_fields:
        built = [_python_tree_view(x, key) for x in items]
        if kind in ("If", "While", "For", "Try", "With", "FunctionDef", "ClassDef", "Module", "IfExp") and key in titles:
            if kind == "Module":
                children.extend(built)
            else:
                children.append({"name": titles[key], "kind": "group", "children": built})
        else:
            children.extend(built)
    name = f"{kind}: {label}" if label not in (None, "") else kind
    detail_text = "\n".join(detail) if detail else None
    return {"name": name, "detail": detail_text, "line": node.get("line"), "column": node.get("column"),
            "children": children}


def _native_ir(node, out, depth=0):
    """Emit transparent structural educational IR from real frontend AST nodes."""
    if not isinstance(node,dict) or depth>50: return
    kind=node.get("name", "Node"); detail=(node.get("detail") or "").replace("\n"," ").strip()
    import re
    normalized=re.sub(r"(?<!^)(?=[A-Z])", "_", kind).upper()
    mapping={"CLASS":"CLASS","METHOD":"FUNCTION","VARIABLE":"DECLARE","FOR_LOOP":"FOR", "FOR_STMT":"FOR", "WHILE_STMT":"WHILE",
             "ENHANCED_FOR_LOOP":"FOR_EACH","WHILE_LOOP":"WHILE","IF":"BRANCH",
             "IF_STMT":"BRANCH","RETURN":"RETURN","RETURN_STMT":"RETURN",
             "METHOD_INVOCATION":"CALL","CALL_EXPR":"CALL","ASSIGNMENT":"ASSIGN",
             "VAR_DECL":"DECLARE","VARDECL":"DECLARE","FUNCTION_DECL":"FUNCTION",
             "CXX_METHOD":"FUNCTION","BINARY_OPERATOR":"BINARY_EXPR","DECL_STMT":"DECLARATION",
             "PLUS":"ADD_EXPR","LESS_THAN_EQUAL":"COMPARE_LE","EQUAL_TO":"COMPARE_EQ",
             "COMPILATION_UNIT":"MODULE", "VARIABLE_STATEMENT":"DECLARE_GROUP",
             "VARIABLE_DECLARATION":"DECLARE", "FUNCTION_DECLARATION":"FUNCTION",
             "FUNCTION_EXPRESSION":"FUNCTION", "CALL_EXPRESSION":"CALL",
             "FOR_STATEMENT":"FOR", "FOR_OF_STATEMENT":"FOR_EACH",
             "IF_STATEMENT":"BRANCH", "RETURN_STATEMENT":"RETURN",
             "BINARY_EXPRESSION":"BINARY_EXPR", "EXPRESSION_STATEMENT":"EVALUATE",
             "TRANSLATION_UNIT_DECL":"MODULE"}
    op=mapping.get(normalized, mapping.get(kind.upper()))
    if op:
        out.append("  "*min(depth,8)+op+(" "+detail[:150] if detail else ""))
    for child in node.get("children",[]): _native_ir(child,out,depth+1)


def _native_symbols(node, symbols):
    if not isinstance(node,dict): return
    kind=node.get("name","").upper(); detail=node.get("detail") or ""
    import re
    if kind=="CLASS":
        m=re.search(r"\bclass\s+(\w+)",detail)
        if m: symbols[m.group(1)]={"kind":"class","type":"class","line":node.get("line"),"scope":"global"}
    elif kind=="METHOD":
        m=re.search(r"([\w\[\]<>.?]+)\s+(\w+)\s*\(",detail)
        if m: symbols[m.group(2)]={"kind":"method","type":m.group(1),"line":node.get("line"),"scope":"class"}
    elif kind=="VARIABLE":
        m=re.search(r"([\w\[\]<>.?]+)\s+(\w+)\s*(?:=|;|,|:|$)",detail)
        if m: symbols[m.group(2)]={"kind":"variable","type":m.group(1),"line":node.get("line"),"scope":"lexical scope"}
    for child in node.get("children",[]): _native_symbols(child,symbols)

def _python_ir(tree):
    """Lower common Python statements into readable educational three-address-style IR."""
    out=["MODULE_BEGIN"]; temp=[0]; label=[0]
    def t(): temp[0]+=1; return f"t{temp[0]}"
    def l(): label[0]+=1; return f"L{label[0]}"
    def expr(n):
        if isinstance(n,ast.Constant): return repr(n.value)
        if isinstance(n,ast.Name): return n.id
        if isinstance(n,ast.BinOp):
            a,b=expr(n.left),expr(n.right); r=t(); op=type(n.op).__name__.upper(); out.append(f"{r} = {a} {op} {b}"); return r
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            a,b=expr(n.left),expr(n.comparators[0]); r=t(); out.append(f"{r} = {a} {type(n.ops[0]).__name__.upper()} {b}"); return r
        if isinstance(n,ast.Call):
            args=", ".join(expr(x) for x in n.args); name=expr(n.func)
            if name in ("print", "console.log"): out.append(f"PRINT {args}"); return "<void>"
            r=t(); out.append(f"{r} = CALL {name}({args})"); return r
        if isinstance(n,ast.UnaryOp): return f"{type(n.op).__name__.upper()} {expr(n.operand)}"
        return ast.dump(n, include_attributes=False)
    def block(body):
        for n in body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
                out.append(f"FUNCTION_BEGIN {n.name}({', '.join(a.arg for a in n.args.args)})"); block(n.body); out.append(f"FUNCTION_END {n.name}")
            elif isinstance(n,ast.ClassDef): out.append(f"CLASS_BEGIN {n.name}"); block(n.body); out.append(f"CLASS_END {n.name}")
            elif isinstance(n,ast.Assign):
                value=expr(n.value)
                for target in n.targets: out.append(f"{expr(target)} = {value}")
            elif isinstance(n,ast.AnnAssign): out.append(f"{expr(n.target)} = {expr(n.value)}")
            elif isinstance(n,ast.AugAssign): out.append(f"{expr(n.target)} = {expr(n.target)} {type(n.op).__name__.upper()} {expr(n.value)}")
            elif isinstance(n,ast.Expr): expr(n.value)
            elif isinstance(n,ast.Return): out.append("RETURN"+(" "+expr(n.value) if n.value else ""))
            elif isinstance(n,ast.If):
                otherwise=l(); done=l(); out.append(f"IF_FALSE {expr(n.test)} GOTO {otherwise}"); block(n.body); out.append(f"GOTO {done}"); out.append(otherwise+":"); block(n.orelse); out.append(done+":")
            elif isinstance(n,(ast.For,ast.AsyncFor)):
                head=l(); end=l(); out.append(f"ITER_INIT {expr(n.iter)} AS {expr(n.target)}"); out.append(head+":"); out.append(f"ITER_NEXT {expr(n.target)} ELSE {end}"); block(n.body); out.append(f"GOTO {head}"); out.append(end+":"); block(n.orelse)
            elif isinstance(n,ast.While):
                head=l(); end=l(); out.append(head+":"); out.append(f"IF_FALSE {expr(n.test)} GOTO {end}"); block(n.body); out.append(f"GOTO {head}"); out.append(end+":")
            elif isinstance(n,(ast.Break,ast.Continue)): out.append(type(n).__name__.upper())
            elif isinstance(n,ast.Pass): out.append("NOP")
    block(tree.body); out.append("MODULE_END"); return out


def _python_symbols(tree):
    symbols={}
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            symbols[node.name]={"kind":type(node).__name__,"line":node.lineno,"scope":"module"}
        elif isinstance(node,(ast.Assign,ast.AnnAssign,ast.NamedExpr)):
            targets=node.targets if isinstance(node,ast.Assign) else [node.target]
            for target in targets:
                for child in ast.walk(target):
                    if isinstance(child,ast.Name) and isinstance(child.ctx,ast.Store):
                        symbols[child.id]={"kind":"variable","line":getattr(child,"lineno",None),"scope":"inferred"}
        elif isinstance(node,ast.arg):
            symbols.setdefault(node.arg,{"kind":"parameter","line":getattr(node,"lineno",None),"scope":"function"})
    return symbols


def _ast_node_types(tree):
    return Counter(type(n).__name__ for n in ast.walk(tree))


def _stage(name, status, summary, description, output):
    return {"name": name, "status": status, "summary": summary,
            "description": description, "output": output}


def _token_tree(tokens):
    """Lexical-stage token structure (not mislabeled as a parsed AST)."""
    return {"name": "TokenStream", "children": [
        {"name": f'{t.get("type", "TOKEN")}: {t.get("value", "")}',
         "line": t.get("line"), "column": t.get("column"), "children": []}
        for t in tokens
    ]}


def _annotated_ast(tree, symbols, issues=None):
    """Attach semantic summary to the syntax tree without mutating its structure."""
    return {"name": "Semantic AST", "detail": f'{len(symbols)} symbol(s); {len(issues or [])} diagnostic(s)',
            "children": [tree] if isinstance(tree, dict) else [],
            "symbols": symbols, "issues": issues or []}


def compile_code(source_code, language):
    language=(language or "").lower().strip()
    if language not in LANGUAGES: raise ValueError(f"Unsupported programming language: {language}")
    if not isinstance(source_code,str) or not source_code.strip(): raise ValueError("Please enter source code.")
    if len(source_code.encode("utf-8")) > 256*1024: raise ValueError("Source code exceeds the 256 KB analysis limit.")
    subset=None; fallback_reason=None
    if language in ("c","cpp"):
        # Built-in subset compiler first (include / main / printf / cout / loops / return ...).
        # Valid code outside the subset is handed to the native GCC/Clang based analysis.
        try:
            subset=compile_c_family(source_code, language)
        except Unsupported as exc:
            fallback_reason=f"uses {exc}, which the built-in subset compiler does not model"
        except SyntaxError as exc:
            try: FRONTENDS[language](source_code)
            except (SyntaxError, RuntimeError): raise exc
            fallback_reason="syntax outside the built-in subset grammar"
    loops=None; source_view=None; ir_diff=None
    if language=="python":
        tokens, tree=FRONTENDS[language](source_code)
        ast_tree=_ast_json(tree)
        tree_visual=_python_tree_view(ast_tree)
        semantic_report=PythonSemanticAnalyzer().analyze(tree)
        symbols=semantic_report["symbols"]
        ir=_python_ir(tree)
        optimized_tree, optimization_report = optimize_python(tree)
        optimized_ast_json = _ast_json(optimized_tree)
        optimized_tree_visual = _python_tree_view(optimized_ast_json)
        optimized_ir = _python_ir(optimized_tree)
        frontend="CPython tokenizer + ast.parse + compile()"
        semantic_desc="Python AST semantic pass completed: module/function scopes, visible-name checks and conservative declaration inventory were analyzed. Warnings are listed when a name may be unresolved; Python remains dynamically typed."
        semantic_status="success"
        ir_status="success"
        ir_desc="Python source AST lowered to educational three-address-style instructions for supported statements."
        opt_status="success"
        opt_summary=(f"Applied {optimization_report['constant_folding']} constant fold(s), "
                     f"{optimization_report['constant_propagation']} constant propagation(s), "
                     f"{optimization_report['dead_code_elimination']} dead assignment removal(s), "
                     f"{optimization_report['branch_folding']} branch fold(s) and "
                     f"{optimization_report['unreachable_code']} unreachable statement removal(s). "
                     f"Instruction count: {len(ir)} → {len(optimized_ir)}.")
        optimization_report.update({"instructions_before":len(ir), "instructions_after":len(optimized_ir),
                                    "instructions_removed":max(0,len(ir)-len(optimized_ir)),
                                    "note":"Conservative AST optimization: constant folding/propagation, constant-branch folding, unreachable-code removal; dead pure local assignments inside functions."})
        source_view=python_source_view(source_code, tree, optimized_tree, optimization_report.pop("events", []))
        ir_diff=python_ir_diff(ir, optimized_ir)
        target_output=TargetCodeGenerator().generate(optimized_ir)
        target_status="success"
        target_summary=f"Generated {len(target_output)} educational stack-machine target instruction(s). This is PolyCompile VM code, not native CPU machine code."
    elif subset is not None:
        tokens=subset["tokens"]; ast_tree=subset["ast"]; tree_visual=_tree_view(ast_tree)
        symbols=subset["symbols"]; semantic_report=subset["semantic_report"]
        ir=subset["tac"]; optimized_ir=subset["optimized_tac"]; optimization_report=subset["optimization_report"]
        loops=subset["loops"]
        trace=optimization_report.pop("trace")
        source_view=tac_source_view(source_code, trace); ir_diff=trace["rows"]
        frontend=subset["frontend"]
        semantic_status="success"
        semantic_desc="Built-in semantic pass checked scopes, declarations, types, required headers (stdio.h / iostream, using namespace std), function calls and break/continue placement. Warnings are listed below."
        ir_status="success"
        ir_desc="The checked AST was lowered to three-address code. Loops (for / while / do-while) become labels, conditional jumps and a back-edge GOTO."
        opt_status="success"
        before,after=len(ir),len(optimized_ir)
        optimization_report.update({"instructions_before":before,"instructions_after":after,"instructions_removed":max(0,before-after),
                                    "note":"Loop-safe TAC optimization: constants are propagated only inside basic blocks (never across a loop label), plus constant folding, branch folding, unreachable-code and dead-assignment removal."})
        opt_summary=(f"Applied {optimization_report['constant_folding']} constant fold(s), "
                     f"{optimization_report['constant_propagation']} constant propagation(s), "
                     f"{optimization_report['dead_code_elimination']} dead assignment removal(s) and "
                     f"{optimization_report['unreachable_code']+optimization_report['control_flow_cleanup']+optimization_report['branch_folding']} control-flow cleanup(s). "
                     f"Instruction count: {before} → {after}.")
        target_output=subset["target"]; target_status="success"; target_summary=target_output["summary"]
    else:
        tokens, outline=FRONTENDS[language](source_code)
        ast_tree=outline.get("ast") or {"name":"FrontendASTUnavailable","children":[]}
        tree_visual=_tree_view(ast_tree)
        symbols={}; _native_symbols(ast_tree,symbols)
        ir=["MODULE_BEGIN"]
        _native_ir(ast_tree,ir)
        ir.append("MODULE_END")
        optimized_ir=list(ir)
        optimization_report={"constant_folding":0,"constant_propagation":0,"dead_code_elimination":0,
                             "instructions_removed":0,"instructions_before":len(ir),"instructions_after":len(ir),
                             "note":"Not run: this language currently has structural AST-derived IR, not executable TAC."}
        frontend=outline["frontend"]+(f" (native fallback: source {fallback_reason})" if fallback_reason else "")
        semantic_desc={"c":"GCC/Clang performed C11 compilation checks, including language semantic diagnostics.","cpp":"GCC/Clang performed C++17 compilation checks, including language semantic diagnostics.","java":"javac performed Java compilation checks, including type and symbol resolution.","javascript":"Node.js validated JavaScript syntax; full static type checking is not part of JavaScript's dynamic language model."}[language]
        semantic_status="success"
        semantic_report={"symbols":symbols,"issues":[],"checks":["native compiler semantic validation"],"checked":1}
        if language == "javascript":
            import shutil, subprocess, tempfile
            from pathlib import Path
            tsc=shutil.which("tsc")
            if tsc:
                with tempfile.TemporaryDirectory(prefix="poly_jscheck_") as td:
                    src=Path(td)/"source.js"; src.write_text(source_code,encoding="utf-8")
                    check=subprocess.run([tsc,"--allowJs","--checkJs","--noEmit","--target","ES2020","--skipLibCheck","--pretty","false",str(src)],text=True,capture_output=True,timeout=20)
                    diagnostics=(check.stdout+check.stderr).strip()
                    semantic_report={"symbols":symbols,"issues":[{"severity":"warning","message":x,"line":None} for x in diagnostics.splitlines()[:30]] if check.returncode else [],"checks":["Node.js syntax validation","TypeScript JavaScript semantic checking"],"checked":2}
                    semantic_desc="Node.js parsed the source and TypeScript checked JavaScript names/types without emitting files." if check.returncode == 0 else "JavaScript parsing succeeded, but TypeScript reported possible semantic/type issues; see diagnostics."
                    semantic_status="success" if check.returncode == 0 else "partial"
            else:
                semantic_status="partial"
                semantic_desc="Node.js syntax validation passed. Install TypeScript to enable additional JavaScript name/type diagnostics."
                semantic_report["checks"]=["Node.js syntax validation"]
        ir_status="partial"
        ir_desc="AST outline converted to structural educational IR; this is not executable three-address code."
        opt_status="partial"
        opt_summary="Not run for this language: its current intermediate representation is structural, so optimizing it could produce misleading results."
        native_target=generate_native_target(source_code,language)
        target_status="success"
        target_summary=native_target["summary"]
        target_output=native_target

    if language != "python":
        optimized_ast_json = ast_tree
        optimized_tree_visual = tree_visual
    lexical_tree = _token_tree(tokens)
    semantic_tree = _annotated_ast(tree_visual, symbols, semantic_report.get("issues", []))
    cross_language = translate_all(source_code, language)
    token_summary=f"{len(tokens)} tokens recognized. The table shows token type, text, and source position."
    statement_count=len(ast_tree.get("body",ast_tree.get("children",[]))) if isinstance(ast_tree,dict) else 0
    rich_semantic = language=="python" or subset is not None
    stages=[
      _stage("Lexical Analysis","success",token_summary,f"{frontend} recognized {len(tokens)} tokens.",{"tokens":tokens,"token_tree":lexical_tree}),
      _stage("Syntax Analysis","success",f"Syntax accepted. AST contains {len(tree_visual.get('children',[]))} top-level node(s).","The source was parsed into a syntax tree.",{"ast":ast_tree,"tree":tree_visual}),
      _stage("Semantic Analysis",semantic_status,f"{len(symbols)} name(s) indexed; {len(semantic_report['issues'])} warning(s) reported." if rich_semantic else f"{len(symbols)} declaration(s) indexed. Native compiler semantic checks passed.",semantic_desc,{"report":semantic_report if rich_semantic else symbols,"annotated_ast":semantic_tree}),
      _stage("Intermediate Code Generation",ir_status,f"Generated {len(ir)} educational intermediate instruction(s).",ir_desc,ir),
      _stage("Code Optimization",opt_status,opt_summary,"Optimization results are shown as counts and before/after instructions.",
             {"before":ir,"after":optimized_ir,"report":optimization_report,"ir_diff":ir_diff,"source_view":source_view}),
      _stage("Target Code Generation",target_status,target_summary,"Target output is generated by the educational VM backend (Python, and C/C++ programs handled by the built-in subset compiler) or the installed native language toolchain (other programs, Java, JavaScript).",target_output)
    ]
    extra={"loops":loops} if loops is not None else {}
    return {**extra,"frontend_mode":("builtin-subset" if subset is not None else ("native-toolchain" if language in ("c","cpp") else "language-frontend")),
            "native_fallback_reason":fallback_reason,"language":language,"frontend":frontend,"tokens":tokens,"ast":json.dumps(ast_tree,ensure_ascii=False,indent=2),"ast_tree":tree_visual,
            "parse_tree":{"parser":frontend,"validated":True,"root":ast_tree},"symbol_table":symbols,"tac":ir,"optimized_tac":optimized_ir,
            "optimization_report":optimization_report,"semantic_report":semantic_report,"target_code":target_output,"stages":stages,
            "lexical_tree":lexical_tree,"semantic_ast":semantic_tree,"optimized_ast":optimized_ast_json,
            "optimized_ast_tree":optimized_tree_visual,"cross_language":cross_language,"source_view":source_view,"ir_diff":ir_diff,
            "summary":{"token_count":len(tokens),"statement_count":statement_count,"symbol_count":len(symbols),
                       "tac_count":len(ir),"optimized_count":len(optimized_ir),"target_instruction_count":len(target_output.get("instructions",[])) if isinstance(target_output,dict) else len(target_output)}}
