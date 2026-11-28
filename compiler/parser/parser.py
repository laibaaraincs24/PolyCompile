
"""Recursive-descent parser for PolyCompile's shared teaching grammar."""

from compiler.parser.ast_nodes import (
    Number, StringLiteral, Identifier, UnaryOperation,
    BinaryOperation, Assignment, IfStatement,
    WhileStatement, Program
)


class Parser:
    DECLARATION_KEYWORDS = {
        "int", "float", "double", "char", "short", "long", "bool",
        "boolean", "String", "string", "let", "const", "var"
    }

    COMPARISON_OPERATORS = {">", "<", ">=", "<=", "==", "!="}
    LOGICAL_OPERATORS = {"&&", "||", "and", "or"}

    def __init__(self, tokens, language="python"):
        self.tokens = tokens
        self.language = (language or "python").lower()
        self.position = 0

    def current(self):
        return (
            self.tokens[self.position]
            if self.position < len(self.tokens)
            else None
        )

    def error(self, message, token=None):
        token = token or self.current()
        if token:
            raise SyntaxError(
                f"{message} at line {token.get('line', '?')}, "
                f"column {token.get('column', '?')}"
            )
        raise SyntaxError(f"{message} at end of input")

    def eat(self, value=None):
        token = self.current()

        if token is None:
            self.error("Unexpected end of input")

        if value is not None and token["value"] != value:
            self.error(
                f"Expected '{value}', got '{token['value']}'",
                token
            )

        self.position += 1
        return token

    def parse_expression(self):
        return self.parse_logical()

    def parse_logical(self):
        node = self.parse_comparison()

        while (
            self.current()
            and self.current()["value"] in self.LOGICAL_OPERATORS
        ):
            op = self.eat()
            node = BinaryOperation(
                node,
                op["value"],
                self.parse_comparison(),
                op["line"]
            )

        return node

    def parse_comparison(self):
        node = self.parse_additive()

        if (
            self.current()
            and self.current()["value"] in self.COMPARISON_OPERATORS
        ):
            op = self.eat()
            node = BinaryOperation(
                node,
                op["value"],
                self.parse_additive(),
                op["line"]
            )

        return node

    def parse_additive(self):
        node = self.parse_term()

        while self.current() and self.current()["value"] in ("+", "-"):
            op = self.eat()
            node = BinaryOperation(
                node, op["value"], self.parse_term(), op["line"]
            )

        return node

    def parse_term(self):
        node = self.parse_unary()

        while self.current() and self.current()["value"] in ("*", "/", "%"):
            op = self.eat()
            node = BinaryOperation(
                node, op["value"], self.parse_unary(), op["line"]
            )

        return node

    def parse_unary(self):
        token = self.current()

        if token and token["value"] in ("+", "-", "!"):
            op = self.eat()
            return UnaryOperation(
                op["value"], self.parse_unary(), op["line"]
            )

        return self.parse_factor()

    def parse_factor(self):
        token = self.current()

        if token is None:
            self.error("Expected an expression")

        if token["type"] == "NUMBER":
            self.eat()
            value = (
                float(token["value"])
                if "." in token["value"]
                else int(token["value"])
            )
            return Number(value, token["line"])

        if token["type"] == "STRING":
            self.eat()
            return StringLiteral(token["value"][1:-1], token["line"])

        if (
            token["type"] == "IDENTIFIER"
            or token["value"] in ("True", "False", "true", "false")
        ):
            self.eat()

            if token["value"] in ("True", "true"):
                return Number(1, token["line"])

            if token["value"] in ("False", "false"):
                return Number(0, token["line"])

            return Identifier(token["value"], token["line"])

        if token["value"] == "(":
            self.eat("(")
            expression = self.parse_expression()
            self.eat(")")
            return expression

        self.error(f"Unexpected token '{token['value']}'", token)

    def parse_assignment(self):
        token = self.current()
        declared_type = None

        if (
            token["type"] == "KEYWORD"
            and token["value"] in self.DECLARATION_KEYWORDS
        ):
            declared_type = self.eat()["value"]
            name = self.current()

            if not name or name["type"] != "IDENTIFIER":
                self.error("Expected variable name", name)

            name = self.eat()

        else:
            if token["type"] != "IDENTIFIER":
                self.error(
                    f"Expected variable name, got '{token['value']}'",
                    token
                )

            name = self.eat()

        self.eat("=")
        value = self.parse_expression()

        if self.current() and self.current()["value"] == ";":
            self.eat(";")

        return Assignment(
            name["value"], value, declared_type, name["line"]
        )

    def parse_block(self, parent_line):
        body = []

        while self.current():
            token = self.current()

            if token["value"] == "else" or token["line"] <= parent_line:
                break

            if token["value"] == "if":
                body.append(self.parse_if())

            elif token["value"] == "while":
                body.append(self.parse_while())

            else:
                body.append(self.parse_assignment())

        if not body:
            self.error("Expected a statement inside block")

        return body

    def parse_if(self):
        if_token = self.eat("if")
        condition = self.parse_expression()
        self.eat(":")
        body = self.parse_block(if_token["line"])

        else_body = None

        if self.current() and self.current()["value"] == "else":
            else_token = self.eat("else")
            self.eat(":")
            else_body = self.parse_block(else_token["line"])

        return IfStatement(
            condition, body, else_body, if_token["line"]
        )

    def parse_while(self):
        while_token = self.eat("while")
        condition = self.parse_expression()
        self.eat(":")
        body = self.parse_block(while_token["line"])

        return WhileStatement(
            condition, body, while_token["line"]
        )

    def parse(self):
        statements = []

        while self.current():
            token = self.current()

            if token["value"] == "if":
                statements.append(self.parse_if())

            elif token["value"] == "while":
                statements.append(self.parse_while())

            elif token["value"] in ("}", "{"):
                self.error(
                    "Brace-style blocks are not part of the current shared grammar",
                    token
                )

            else:
                statements.append(self.parse_assignment())

        return Program(statements)
