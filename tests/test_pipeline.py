
from compiler.pipeline import compile_code

source_code = """
age = 16

if age >= 18:
    result = 1
else:
    result = 0
"""

try:
    result = compile_code(source_code, "python")

    print("========== IF-ELSE TEST ==========")

    print("\nTOKENS:")
    for token in result["tokens"]:
        print(token)

    print("\nAST:")
    print(result["ast"])

    print("\nSYMBOL TABLE:")
    print(result["symbol_table"])

    print("\nORIGINAL TAC:")
    for instruction in result["tac"]:
        print(instruction)

    print("\nOPTIMIZED TAC:")
    for instruction in result["optimized_tac"]:
        print(instruction)

    print("\nCompilation: SUCCESS")

except Exception as error:
    print("Compilation Error:", error)
