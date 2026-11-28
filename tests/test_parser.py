
from compiler.lexer.tokenizer import tokenize
from compiler.parser.parser import Parser


source_code = "age = 20 + 5 * 2"

# Step 1: Convert source code into tokens
tokens = tokenize(source_code, "python")

# Step 2: Convert tokens into AST
parser = Parser(tokens)
ast = parser.parse()

# Step 3: Display AST
print("========== POLYCOMPILE AST ==========")
print(ast)
