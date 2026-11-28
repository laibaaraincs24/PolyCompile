
"""Convert AST dataclasses into a JSON-safe tree for the browser visualizer."""

from compiler.parser.ast_nodes import (
    Number,
    StringLiteral,
    Identifier,
    UnaryOperation,
    BinaryOperation,
    Assignment,
    IfStatement,
    WhileStatement,
    Program
)


def build_ast_tree(node):

    if isinstance(node, Program):
        return {
            "name": "Program",
            "kind": "program",
            "children": [
                build_ast_tree(item)
                for item in node.statements
            ]
        }

    if isinstance(node, Assignment):
        return {
            "name": f"Assignment: {node.name}",
            "kind": "assignment",
            "line": node.line,
            "children": [build_ast_tree(node.value)]
        }

    if isinstance(node, BinaryOperation):
        return {
            "name": f"Operator: {node.operator}",
            "kind": "operator",
            "line": node.line,
            "children": [
                build_ast_tree(node.left),
                build_ast_tree(node.right)
            ]
        }

    if isinstance(node, UnaryOperation):
        return {
            "name": f"Unary: {node.operator}",
            "kind": "operator",
            "line": node.line,
            "children": [build_ast_tree(node.operand)]
        }

    if isinstance(node, Number):
        return {
            "name": f"Number: {node.value}",
            "kind": "literal",
            "line": node.line,
            "children": []
        }

    if isinstance(node, StringLiteral):
        return {
            "name": f"String: {node.value}",
            "kind": "literal",
            "line": node.line,
            "children": []
        }

    if isinstance(node, Identifier):
        return {
            "name": f"Identifier: {node.name}",
            "kind": "identifier",
            "line": node.line,
            "children": []
        }

    if isinstance(node, IfStatement):
        children = [
            {
                "name": "Condition",
                "kind": "branch",
                "children": [build_ast_tree(node.condition)]
            },
            {
                "name": "If Body",
                "kind": "branch",
                "children": [
                    build_ast_tree(item)
                    for item in node.body
                ]
            }
        ]

        if node.else_body:
            children.append({
                "name": "Else Body",
                "kind": "branch",
                "children": [
                    build_ast_tree(item)
                    for item in node.else_body
                ]
            })

        return {
            "name": "If Statement",
            "kind": "control",
            "line": node.line,
            "children": children
        }

    if isinstance(node, WhileStatement):
        return {
            "name": "While Loop",
            "kind": "control",
            "line": node.line,
            "children": [
                {
                    "name": "Condition",
                    "kind": "branch",
                    "children": [build_ast_tree(node.condition)]
                },
                {
                    "name": "Loop Body",
                    "kind": "branch",
                    "children": [
                        build_ast_tree(item)
                        for item in node.body
                    ]
                }
            ]
        }

    raise TypeError(
        f"Unsupported AST node: {type(node).__name__}"
    )


def build_parse_tree(ast):
    """Teaching view: parse tree summary based on the constructed AST."""
    return build_ast_tree(ast)
