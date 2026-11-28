"""Built-in C / C++ subset compiler (lexer -> parser -> semantic -> TAC -> optimizer -> stack code).

Anything outside the subset raises ``Unsupported`` so the caller can fall back to the
native GCC/Clang based analysis.
"""
from .errors import Unsupported, SemanticError
from .lexer import tokenize
from .parser import Parser
from .semantic import Analyzer
from .lowering import Lowerer
from .optimizer import optimize
from .target import generate as generate_target
from .vm import run_tac

__all__ = ["compile_c_family", "Unsupported", "SemanticError"]


def compile_c_family(source: str, language: str, progress: dict = None) -> dict:
    """Run the six stages. ``progress`` (optional dict) is filled stage by stage, so when a stage
    raises, the caller still has the tokens / partial AST / etc. produced before the failure."""
    progress = progress if progress is not None else {}
    try:
        tokens = tokenize(source, language)
    except SyntaxError as exc:
        progress["tokens"] = [t.as_dict() for t in getattr(exc, "tokens", [])]
        raise
    progress["tokens"] = [t.as_dict() for t in tokens]
    parser = Parser(tokens, language)
    try:
        root = parser.parse_program()
    except SyntaxError:
        tree, open_node = parser.partial_tree()
        progress["partial_ast"], progress["partial_open_node"] = tree, open_node
        raise
    progress["ast"] = root.to_dict()
    try:
        analyzer = Analyzer(language).analyze(root)
    except SemanticError:
        raise
    progress["symbols"] = analyzer.symbols
    lowerer = Lowerer()
    tac = lowerer.program(root)
    optimized, report = optimize(tac, lowerer.lines)
    stack_code = generate_target(optimized)
    sim = run_tac(optimized)
    loops = dict(lowerer.stats)
    loops["total"] = sum(loops.values())
    label = "C" if language == "c" else "C++"
    checks = ["declared-before-use and scope rules", "type rules (numeric operands, % on integers)",
              "required headers (" + ("stdio.h" if language == "c" else "iostream / stdio") + ")",
              "function calls and return statements", "break/continue only inside loops"]
    if language == "cpp": checks.insert(2, "'using namespace std' / std:: qualification")
    return {
        "frontend": f"PolyCompile built-in {label} subset compiler (lexer + recursive-descent parser)",
        "tokens": [t.as_dict() for t in tokens],
        "ast": root.to_dict(),
        "symbols": analyzer.symbols,
        "semantic_report": {"symbols": analyzer.symbols, "issues": analyzer.issues, "checks": checks,
                            "checked": len(checks), "loops": loops},
        "tac": tac, "optimized_tac": optimized, "optimization_report": report,
        "target": {"kind": "Educational stack-machine code", "backend": "PolyCompile VM",
                   "instructions": stack_code,
                   "summary": f"Generated {len(stack_code)} stack-machine instruction(s) from the optimized three-address code. This is PolyCompile VM code, not native CPU machine code.",
                   "simulated_output": sim["output"], "simulation": {k: sim[k] for k in ("exit_code", "steps", "error")}},
        "loops": loops,
    }
