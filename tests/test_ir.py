
from compiler.lexer.tokenizer import tokenize
from compiler.parser.parser import Parser
from compiler.intermediate.ir_generator import IRGenerator

source_code = "age = 20 + 5 * 2"

# Step 1: Lexical Analysis
tokens = tokenize(source_code, "python")

# Step 2: Syntax Analysis
ast = Parser(tokens).parse()

# Step 3: Intermediate Code Generation
generator = IRGenerator()
instructions = generator.generate(ast)

print("========== THREE ADDRESS CODE ==========")

for instruction in instructions:
    print(instruction)
