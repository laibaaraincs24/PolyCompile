
from compiler.lexer.tokenizer import tokenize
from compiler.parser.parser import Parser
from compiler.semantic.semantic_analyzer import SemanticAnalyzer


# Test 1: Valid program
source_code = """
age = 20
marks = age + 5
"""

print("========== TEST 1: VALID PROGRAM ==========")

tokens = tokenize(source_code, "python")
ast = Parser(tokens).parse()

analyzer = SemanticAnalyzer()
symbol_table = analyzer.analyze(ast)

print("Semantic Analysis: SUCCESS")
print("Symbol Table:", symbol_table)


# Test 2: Undefined variable
source_code = "marks = age + 5"

print("\n========== TEST 2: INVALID PROGRAM ==========")

tokens = tokenize(source_code, "python")
ast = Parser(tokens).parse()

analyzer = SemanticAnalyzer()

try:
    analyzer.analyze(ast)
except NameError as error:
    print("Semantic Error:", error)
