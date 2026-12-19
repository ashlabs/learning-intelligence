"""Bounded mathematical expression evaluation."""

import ast
import re
from fractions import Fraction

MAX_EXPRESSION_LENGTH = 256
MAX_AST_NODES = 64
MAX_DEPTH = 16
MAX_VALUE_BITS = 256
MAX_EXPONENT = 12

ALLOWED_CHARACTERS = re.compile(r"[0-9 \t.+\-*/()]+")


class MathExpressionError(ValueError):
    """Invalid or unsupported mathematical expression."""


def bounded_value(value: Fraction) -> Fraction:
    """Reject excessively large intermediate values."""
    if (
        value.numerator.bit_length() > MAX_VALUE_BITS
        or value.denominator.bit_length() > MAX_VALUE_BITS
    ):
        raise MathExpressionError("Mathematical value exceeds limits")

    return value


def _evaluate(
    node: ast.AST,
    source: str,
    depth: int = 0,
) -> Fraction:
    if depth > MAX_DEPTH:
        raise MathExpressionError("Expression is too deeply nested")

    if isinstance(node, ast.Constant):
        if type(node.value) not in (int, float):
            raise MathExpressionError("Unsupported numeric value")

        token = ast.get_source_segment(source, node)

        if token is None:
            raise MathExpressionError("Invalid numeric value")

        return bounded_value(Fraction(token))

    if isinstance(node, ast.UnaryOp):
        value = _evaluate(node.operand, source, depth + 1)

        if isinstance(node.op, ast.UAdd):
            return value

        if isinstance(node.op, ast.USub):
            return -value

        raise MathExpressionError("Unsupported unary operator")

    if isinstance(node, ast.BinOp):
        left = _evaluate(node.left, source, depth + 1)
        right = _evaluate(node.right, source, depth + 1)

        if isinstance(node.op, ast.Add):
            result = left + right

        elif isinstance(node.op, ast.Sub):
            result = left - right

        elif isinstance(node.op, ast.Mult):
            result = left * right

        elif isinstance(node.op, ast.Div):
            if right == 0:
                raise MathExpressionError("Division by zero")

            result = left / right

        elif isinstance(node.op, ast.Pow):
            if right.denominator != 1 or abs(right.numerator) > MAX_EXPONENT:
                raise MathExpressionError("Unsupported exponent")

            if left == 0 and right <= 0:
                raise MathExpressionError("Undefined exponentiation")

            result = left**right.numerator

        else:
            raise MathExpressionError("Unsupported operator")

        return bounded_value(result)

    raise MathExpressionError("Unsupported expression")


def parse_expression(expression: str) -> tuple[str, ast.AST]:
    """Parse a bounded mathematical expression."""
    if not isinstance(expression, str) or len(expression) > MAX_EXPRESSION_LENGTH:
        raise MathExpressionError("Invalid expression length")

    source = expression.strip().translate(
        str.maketrans(
            {
                "×": "*",
                "÷": "/",
                "−": "-",
                "^": "**",
            }
        )
    )

    if len(source) > MAX_EXPRESSION_LENGTH or not ALLOWED_CHARACTERS.fullmatch(source):
        raise MathExpressionError("Invalid mathematical expression")

    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError, ValueError, RecursionError:
        raise MathExpressionError("Invalid expression syntax") from None

    if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
        raise MathExpressionError("Expression is too complex")

    return source, tree.body


def evaluate_expression(expression: str) -> Fraction:
    """Evaluate a restricted mathematical expression exactly."""
    source, node = parse_expression(expression)
    return _evaluate(node, source)
