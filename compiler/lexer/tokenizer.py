"""Lexer for the documented PolyCompile common-language subset."""
import re

KEYWORDS = {
    "python": {"if", "else", "elif", "while", "for", "in", "def", "return", "class", "import", "from", "as", "pass", "break", "continue", "and", "or", "not", "True", "False", "None", "print"},
    "c": {"if", "else", "while", "for", "return", "break", "continue", "void", "int", "float", "double", "char", "short", "long", "struct", "switch", "case", "default"},
    "cpp": {"if", "else", "while", "for", "return", "break", "continue", "void", "int", "float", "double", "char", "string", "bool", "class", "public", "private", "protected", "namespace", "using", "new", "delete", "true", "false", "cout", "cin"},
    "java": {"if", "else", "while", "for", "return", "break", "continue", "void", "int", "float", "double", "char", "boolean", "String", "class", "public", "private", "static", "new", "this", "true", "false", "null"},
    "javascript": {"if", "else", "while", "for", "return", "break", "continue", "function", "let", "const", "var", "class", "new", "this", "true", "false", "null", "undefined", "console", "log"}
}

PATTERN = re.compile(
    r"(?P<COMMENT>//[^\n]*|/\*[\s\S]*?\*/|#[^\n]*)"
    r"|(?P<STRING>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
    r"|(?P<NUMBER>\d+(?:\.\d+)?)"
    r"|(?P<IDENTIFIER>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<OPERATOR>==|!=|<=|>=|\+\+|--|\+=|-=|\*=|/=|&&|\|\||[+\-*/%=<>!])"
    r"|(?P<SYMBOL>[(){}\[\],;:.])"
    r"|(?P<WHITESPACE>\s+)"
)


def tokenize(source_code, language):
    language = (language or "").lower()
    if language not in KEYWORDS:
        raise ValueError(f"Unsupported programming language: {language}")

    tokens = []
    position = 0
    line = 1
    column = 1

    while position < len(source_code):
        match = PATTERN.match(source_code, position)
        if not match:
            char = source_code[position]
            raise SyntaxError(f"Unexpected character {char!r} at line {line}, column {column}")

        token_type = match.lastgroup
        token_value = match.group()
        start_line, start_column = line, column

        if token_type == "WHITESPACE":
            newline_count = token_value.count("\n")
            if newline_count:
                line += newline_count
                column = len(token_value.rsplit("\n", 1)[-1]) + 1
            else:
                column += len(token_value)
        elif token_type != "COMMENT":
            if token_type == "IDENTIFIER" and token_value in KEYWORDS[language]:
                token_type = "KEYWORD"
            tokens.append({"type": token_type, "value": token_value, "line": start_line, "column": start_column})
            column += len(token_value)
        else:
            newline_count = token_value.count("\n")
            if newline_count:
                line += newline_count
                column = len(token_value.rsplit("\n", 1)[-1]) + 1
            else:
                column += len(token_value)

        position = match.end()

    return tokens
