
from compiler.lexer.tokenizer import tokenize
from compiler.parser.parser import Parser
from compiler.intermediate.ir_generator import IRGenerator
from compiler.optimization.optimizer import Optimizer

source_code = "age = 20 + 5 * 2"

# Step 1: Tokenization
tokens = tokenize(source_code, "python")

# Step 2: Parsing
ast = Parser(tokens).parse()

# Step 3: Generate TAC
generator = IRGenerator()
instructions = generator.generate(ast)

# Step 4: Optimize TAC
optimizer = Optimizer()
optimized_code = optimizer.optimize(instructions)

print("========== ORIGINAL TAC ==========")

for instruction in instructions:
    print(instruction)

print("\n========== OPTIMIZED TAC ==========")

for instruction in optimized_code:
    print(instruction)
