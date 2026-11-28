
from compiler.lexer.tokenizer import tokenize

test_cases = {
    "python": "if age > 18: print(age)",
    "c": "int age = 20;",
    "cpp": "int age = 20;",
    "java": "public class Student {}",
    "javascript": "let age = 20;"
}

for language, source_code in test_cases.items():

    print("\n==========", language.upper(), "==========")

    tokens = tokenize(source_code, language)

    for token in tokens:
        print(f"{token['type']:<12} {token['value']}")
