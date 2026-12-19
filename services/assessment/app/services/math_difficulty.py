"""Pedagogical difficulty rules for canonical mathematics skills."""

import ast
from dataclasses import dataclass
from fractions import Fraction
from math import gcd
from operator import add, mul, sub, truediv

from app.models.assessment_item import ItemDifficulty
from app.schemas.math_item import MathItemCandidate
from app.schemas.math_problem import (
    ArithmeticProblem,
    LinearEquationProblem,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.services.math_engine import parse_expression
from app.services.math_problem_solver import (
    UNIT_FACTORS,
    MathProblemError,
    parse_rational,
    solve_problem,
)

FOUNDATIONAL = ItemDifficulty.FOUNDATIONAL
STANDARD = ItemDifficulty.STANDARD
ADVANCED = ItemDifficulty.ADVANCED

OPERATIONS = {
    ast.Add: add,
    ast.Sub: sub,
    ast.Mult: mul,
    ast.Div: truediv,
}

PRECEDENCE = {
    ast.Add: 1,
    ast.Sub: 1,
    ast.Mult: 2,
    ast.Div: 2,
    ast.Pow: 3,
}


class DifficultyError(MathProblemError):
    """Problem does not satisfy the target skill's difficulty policy."""


@dataclass(frozen=True, slots=True)
class Operand:
    value: Fraction
    denominator: int


@dataclass(frozen=True, slots=True)
class ArithmeticProfile:
    operands: tuple[Operand, ...]
    operations: tuple[type[ast.operator], ...]
    value: Fraction


def _integer_literal(node: ast.AST) -> int | None:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value

    if isinstance(node, ast.UnaryOp):
        value = _integer_literal(node.operand)

        if value is not None:
            if isinstance(node.op, ast.USub):
                return -value

            if isinstance(node.op, ast.UAdd):
                return value

    return None


def _operand(node: ast.AST, fractions: bool) -> Operand | None:
    integer = _integer_literal(node)

    if integer is not None:
        return Operand(Fraction(integer), 1)

    if not fractions:
        return None

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        numerator = _integer_literal(node.left)
        denominator = _integer_literal(node.right)

        if numerator is not None and denominator not in (None, 0):
            return Operand(
                Fraction(numerator, denominator),
                abs(denominator),
            )

    if isinstance(node, ast.UnaryOp):
        inner = _operand(node.operand, fractions)

        if inner is not None:
            value = -inner.value if isinstance(node.op, ast.USub) else inner.value

            return Operand(value, inner.denominator)

    return None


def _arithmetic_profile(
    problem: ArithmeticProblem,
    allowed: tuple[type[ast.operator], ...],
    fractions: bool,
) -> ArithmeticProfile:
    _, root = parse_expression(problem.expression)

    operands: list[Operand] = []
    operations: list[type[ast.operator]] = []

    def visit(node: ast.AST) -> Fraction:
        operand = _operand(node, fractions)

        if operand is not None:
            operands.append(operand)
            return operand.value

        if not isinstance(node, ast.BinOp):
            raise DifficultyError("Unsupported operand for target skill")

        operator_type = type(node.op)

        if operator_type not in allowed:
            raise DifficultyError("Operation outside target skill")

        left = visit(node.left)
        right = visit(node.right)

        operations.append(operator_type)

        value = OPERATIONS[operator_type](left, right)

        if not fractions and value.denominator != 1:
            raise DifficultyError("Expected integer intermediate result")

        return value

    value = visit(root)

    if not 1 <= len(operations) <= 3:
        raise DifficultyError("Unsupported number of operations")

    if fractions and not any(operand.value.denominator != 1 for operand in operands):
        raise DifficultyError("Question must require fraction arithmetic")

    return ArithmeticProfile(
        tuple(operands),
        tuple(operations),
        value,
    )


def _classify_arithmetic(
    problem: ArithmeticProblem,
    skill_code: str,
) -> ItemDifficulty:
    fractions = skill_code in {"MATH-004", "MATH-006"}

    addition = skill_code in {"MATH-003", "MATH-004"}

    allowed = (ast.Add, ast.Sub) if addition else (ast.Mult, ast.Div)

    profile = _arithmetic_profile(problem, allowed, fractions)

    if len(profile.operations) > 1:
        return ADVANCED

    if not fractions:
        if any(operand.value < 0 for operand in profile.operands) or profile.value < 0:
            return STANDARD

        return FOUNDATIONAL

    if any(operand.value < 0 or abs(operand.value) >= 1 for operand in profile.operands):
        return STANDARD

    if addition:
        denominators = {operand.denominator for operand in profile.operands}

        return FOUNDATIONAL if len(denominators) == 1 else STANDARD

    if ast.Div in profile.operations:
        return STANDARD

    left, right = profile.operands

    simplification_required = (
        gcd(
            abs(left.value.numerator * right.value.numerator),
            left.value.denominator * right.value.denominator,
        )
        > 1
    )

    return STANDARD if simplification_required else FOUNDATIONAL


def _terminates(value: Fraction) -> bool:
    denominator = value.denominator

    for factor in (2, 5):
        while denominator % factor == 0:
            denominator //= factor

    return denominator == 1


def _classify_representation(
    candidate: MathItemCandidate,
    problem: RepresentationConversionProblem,
    value: Fraction,
) -> ItemDifficulty:
    if problem.target_format in {"decimal", "percent"} and not _terminates(value):
        if candidate.rules.rounding_places is None:
            raise DifficultyError("Nonterminating conversion requires explicit rounding")
        return ADVANCED

    if (
        problem.source_format == "percent"
        and problem.target_format == "fraction"
        and (value * 100).denominator != 1
    ):
        return ADVANCED

    if {problem.source_format, problem.target_format} == {
        "decimal",
        "percent",
    }:
        return FOUNDATIONAL

    return FOUNDATIONAL if (value * 100).denominator == 1 else STANDARD


def _classify_equation(
    problem: LinearEquationProblem,
    solution: Fraction,
) -> ItemDifficulty:
    a = parse_rational(problem.a)
    b = parse_rational(problem.b)
    c = parse_rational(problem.c)

    steps = int(a != 1) + int(b != 0)

    if steps == 0:
        raise DifficultyError("Equation requires no solving operation")

    fractional = any(value.denominator != 1 for value in (a, b, c, solution))

    if steps == 2 and (fractional or a < 0):
        return ADVANCED

    if steps == 1 and not fractional and a > 0:
        return FOUNDATIONAL

    return STANDARD


def _has_meaningful_grouping(node: ast.BinOp) -> bool:
    parent = type(node.op)

    for child in (node.left, node.right):
        if isinstance(child, ast.BinOp):
            child_type = type(child.op)

            if PRECEDENCE[child_type] < PRECEDENCE[parent]:
                return True

            if (
                child is node.right
                and parent in {ast.Sub, ast.Div}
                and PRECEDENCE[child_type] == PRECEDENCE[parent]
            ):
                return True

    return False


def _classify_order_of_operations(
    problem: ArithmeticProblem,
) -> ItemDifficulty:
    _, root = parse_expression(problem.expression)

    operations = [node for node in ast.walk(root) if isinstance(node, ast.BinOp)]

    if not 2 <= len(operations) <= 5:
        raise DifficultyError("Expected two to five mathematical operations")

    types = {type(node.op) for node in operations}

    grouped = any(_has_meaningful_grouping(node) for node in operations)

    if len(types) == 1 and not grouped:
        raise DifficultyError("Insufficient order-of-operations reasoning")

    if ast.Pow in types or len(operations) >= 4:
        return ADVANCED

    if grouped or len(operations) == 3:
        return STANDARD

    return FOUNDATIONAL


def _is_power_of_ten(value: int) -> bool:
    digits = str(value)
    return digits.startswith("1") and set(digits[1:]) <= {"0"}


def _classify_unit_conversion(
    problem: UnitConversionProblem,
    solution: Fraction,
) -> ItemDifficulty:
    if problem.source_unit == problem.target_unit:
        raise DifficultyError("Conversion units must differ")

    source = UNIT_FACTORS[problem.source_unit][1]
    target = UNIT_FACTORS[problem.target_unit][1]

    ratio = source / target
    quantity = parse_rational(problem.value)

    if ratio.numerator > 1 and ratio.denominator > 1:
        return ADVANCED

    decimal_scale = (ratio.denominator == 1 and _is_power_of_ten(ratio.numerator)) or (
        ratio.numerator == 1 and _is_power_of_ten(ratio.denominator)
    )

    if decimal_scale and quantity.denominator == 1 and solution.denominator == 1:
        return FOUNDATIONAL

    return STANDARD


def classify_math_difficulty(
    candidate: MathItemCandidate,
    skill_code: str,
) -> ItemDifficulty:
    """Classify a problem relative to a specific canonical skill."""
    problem = candidate.problem
    solved = solve_problem(problem)

    match skill_code:
        case "MATH-001" if isinstance(problem, RepresentationConversionProblem):
            return _classify_representation(candidate, problem, solved.value)

        case "MATH-002" if isinstance(problem, LinearEquationProblem):
            return _classify_equation(problem, solved.value)

        case "MATH-003" | "MATH-004" | "MATH-005" | "MATH-006" if isinstance(
            problem, ArithmeticProblem
        ):
            return _classify_arithmetic(problem, skill_code)

        case "MATH-007" if isinstance(problem, ArithmeticProblem):
            return _classify_order_of_operations(problem)

        case "MATH-008" if isinstance(problem, UnitConversionProblem):
            return _classify_unit_conversion(problem, solved.value)

        case _:
            raise DifficultyError("Problem family incompatible with target skill")
