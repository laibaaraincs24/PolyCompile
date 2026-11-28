
"""Semantic checks and symbol metadata for the supported language subset."""

from compiler.parser.ast_nodes import (
    Program, Assignment, IfStatement, WhileStatement,
    Number, StringLiteral, Identifier, UnaryOperation,
    BinaryOperation
)


class SemanticAnalyzer:
    def __init__(self):
        self.symbol_table = {}
        self.errors = []

    def infer_expression(self, node):
        if isinstance(node, Number):
            return "int" if isinstance(node.value, int) else "float"

        if isinstance(node, StringLiteral):
            return "string"

        if isinstance(node, Identifier):
            if node.name not in self.symbol_table:
                raise NameError(
                    f"Undefined variable '{node.name}' at line {node.line}"
                )
            return self.symbol_table[node.name]["type"]

        if isinstance(node, UnaryOperation):
            operand_type = self.infer_expression(node.operand)

            if node.operator in ("+", "-") and operand_type not in (
                "int", "float", "unknown"
            ):
                raise TypeError(
                    f"Unary '{node.operator}' requires a numeric value "
                    f"at line {node.line}"
                )

            return "bool" if node.operator == "!" else operand_type

        if isinstance(node, BinaryOperation):
            left_type = self.infer_expression(node.left)
            right_type = self.infer_expression(node.right)

            if node.operator in ("+", "-", "*", "/", "%"):
                numeric = ("int", "float", "unknown")

                if left_type not in numeric or right_type not in numeric:
                    raise TypeError(
                        f"Operator '{node.operator}' requires numeric "
                        f"operands at line {node.line}"
                    )

                return (
                    "float"
                    if "float" in (left_type, right_type)
                    or node.operator == "/"
                    else "int"
                )

            if node.operator in (
                ">", "<", ">=", "<=", "==", "!=",
                "&&", "||", "and", "or"
            ):
                return "bool"

        return "unknown"

    @staticmethod
    def normalize_declared_type(declared_type):
        if not declared_type:
            return None

        return {
            "double": "float",
            "short": "int",
            "long": "int",
            "char": "string",
            "String": "string",
            "string": "string",
            "boolean": "bool",
            "bool": "bool",
            "let": None,
            "const": None,
            "var": None
        }.get(declared_type, declared_type)

    def analyze_assignment(self, statement):
        existing = self.symbol_table.get(statement.name)

        if statement.declared_type and existing:
            raise NameError(
                f"Variable '{statement.name}' is already declared "
                f"(line {statement.line})"
            )

        if existing and existing.get("constant"):
            raise TypeError(
                f"Cannot reassign constant '{statement.name}' "
                f"at line {statement.line}"
            )

        inferred = self.infer_expression(statement.value)
        declared = self.normalize_declared_type(
            statement.declared_type
        )

        if declared and declared in ("int", "float", "string", "bool"):
            if declared == "int" and inferred == "float":
                raise TypeError(
                    f"Cannot assign float expression to int variable "
                    f"'{statement.name}' at line {statement.line}"
                )

            if (
                declared != inferred
                and inferred != "unknown"
                and not (declared == "float" and inferred == "int")
            ):
                raise TypeError(
                    f"Type mismatch for '{statement.name}': "
                    f"declared {declared}, got {inferred} "
                    f"at line {statement.line}"
                )

        final_type = declared or inferred

        self.symbol_table[statement.name] = {
            "type": final_type,
            "declared_type": statement.declared_type or "inferred",
            "initialized": True,
            "line": statement.line,
            "scope": "program",
            "constant": statement.declared_type == "const"
        }

    def analyze_statements(self, statements):
        for statement in statements:

            if isinstance(statement, Assignment):
                self.analyze_assignment(statement)

            elif isinstance(statement, IfStatement):
                self.infer_expression(statement.condition)

                before = {
                    key: value.copy()
                    for key, value in self.symbol_table.items()
                }

                self.symbol_table = {
                    key: value.copy()
                    for key, value in before.items()
                }

                self.analyze_statements(statement.body)

                if_state = {
                    key: value.copy()
                    for key, value in self.symbol_table.items()
                }

                if statement.else_body:
                    self.symbol_table = {
                        key: value.copy()
                        for key, value in before.items()
                    }

                    self.analyze_statements(statement.else_body)

                    else_state = {
                        key: value.copy()
                        for key, value in self.symbol_table.items()
                    }

                    merged = {
                        key: value.copy()
                        for key, value in before.items()
                    }

                    for key in set(if_state) & set(else_state):
                        if (
                            if_state[key]["type"]
                            != else_state[key]["type"]
                        ):
                            raise TypeError(
                                f"Inconsistent types for "
                                f"'{key}' across if/else branches "
                                f"at line {statement.line}"
                            )

                        merged[key] = if_state[key]

                    self.symbol_table = merged

                else:
                    self.symbol_table = before

            elif isinstance(statement, WhileStatement):
                self.infer_expression(statement.condition)

                before = {
                    key: value.copy()
                    for key, value in self.symbol_table.items()
                }

                self.analyze_statements(statement.body)

                # A while loop may execute zero times.
                # Therefore, restore the pre-loop symbol state.
                self.symbol_table = before

    def analyze(self, program):
        if not isinstance(program, Program):
            raise TypeError("Expected a Program AST")

        self.analyze_statements(program.statements)

        return self.symbol_table
