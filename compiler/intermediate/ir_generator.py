
"""Three-address-code generator for PolyCompile's AST."""

from compiler.parser.ast_nodes import (
    Program, Assignment, IfStatement, WhileStatement,
    Number, StringLiteral, Identifier,
    UnaryOperation, BinaryOperation
)


class IRGenerator:
    def __init__(self):
        self.instructions = []
        self.temp_count = 0
        self.label_count = 0

    def new_temp(self):
        self.temp_count += 1
        return f"t{self.temp_count}"

    def new_label(self):
        self.label_count += 1
        return f"L{self.label_count}"

    def generate_expression(self, node):
        if isinstance(node, Number):
            return str(node.value)

        if isinstance(node, StringLiteral):
            return repr(node.value)

        if isinstance(node, Identifier):
            return node.name

        if isinstance(node, UnaryOperation):
            operand = self.generate_expression(node.operand)
            temp = self.new_temp()
            self.instructions.append(
                f"{temp} = {node.operator}{operand}"
            )
            return temp

        if isinstance(node, BinaryOperation):
            left = self.generate_expression(node.left)
            right = self.generate_expression(node.right)

            temp = self.new_temp()
            self.instructions.append(
                f"{temp} = {left} {node.operator} {right}"
            )
            return temp

        raise TypeError(
            f"Unsupported expression: {type(node).__name__}"
        )

    def generate_assignment(self, statement):
        value = self.generate_expression(statement.value)
        self.instructions.append(
            f"{statement.name} = {value}"
        )

    def generate_statements(self, statements):
        for statement in statements:
            if isinstance(statement, Assignment):
                self.generate_assignment(statement)

            elif isinstance(statement, IfStatement):
                self.generate_if(statement)

            elif isinstance(statement, WhileStatement):
                self.generate_while(statement)

            else:
                raise TypeError(
                    f"Unsupported statement: "
                    f"{type(statement).__name__}"
                )

    def generate_if(self, statement):
        condition = self.generate_expression(
            statement.condition
        )

        else_label = self.new_label()
        end_label = self.new_label()

        false_target = (
            else_label if statement.else_body else end_label
        )

        self.instructions.append(
            f"ifFalse {condition} goto {false_target}"
        )

        self.generate_statements(statement.body)

        if statement.else_body:
            self.instructions.append(
                f"goto {end_label}"
            )

            self.instructions.append(
                f"{else_label}:"
            )

            self.generate_statements(statement.else_body)

        self.instructions.append(
            f"{end_label}:"
        )

    def generate_while(self, statement):
        start_label = self.new_label()
        end_label = self.new_label()

        # Beginning of loop
        self.instructions.append(
            f"{start_label}:"
        )

        # Evaluate loop condition
        condition = self.generate_expression(
            statement.condition
        )

        # Exit when condition becomes false
        self.instructions.append(
            f"ifFalse {condition} goto {end_label}"
        )

        # Generate loop body
        self.generate_statements(statement.body)

        # Return to loop condition
        self.instructions.append(
            f"goto {start_label}"
        )

        # Loop exit
        self.instructions.append(
            f"{end_label}:"
        )

    def generate(self, program):
        if not isinstance(program, Program):
            raise TypeError("Expected a Program AST")

        self.generate_statements(program.statements)

        return self.instructions
