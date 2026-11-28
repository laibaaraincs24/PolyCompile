
"""AST node definitions used by the PolyCompile educational compiler."""
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Number:
    value: Any
    line: int = 0


@dataclass
class StringLiteral:
    value: str
    line: int = 0


@dataclass
class Identifier:
    name: str
    line: int = 0


@dataclass
class UnaryOperation:
    operator: str
    operand: Any
    line: int = 0


@dataclass
class BinaryOperation:
    left: Any
    operator: str
    right: Any
    line: int = 0


@dataclass
class Assignment:
    name: str
    value: Any
    declared_type: Optional[str] = None
    line: int = 0


@dataclass
class IfStatement:
    condition: Any
    body: list
    else_body: list = None
    line: int = 0


@dataclass
class WhileStatement:
    condition: Any
    body: list
    line: int = 0


@dataclass
class Program:
    statements: list = field(default_factory=list)
