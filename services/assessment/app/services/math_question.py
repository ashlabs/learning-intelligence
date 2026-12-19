"""Deterministic rendering and identity for mathematical questions."""

import ast
import hashlib
import json
from fractions import Fraction

from pydantic import BaseModel, ConfigDict

from app.schemas.math_item import MathItemCandidate
from app.schemas.math_problem import (
    ArithmeticProblem,
    LinearEquationProblem,
    MathProblem,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.services.math_engine import parse_expression
from app.services.math_problem_solver import (
    MathProblemError,
    parse_rational,
    parse_representation,
    solve_problem,
)
from app.services.math_verification import MathVerificationEngine


class RenderedChoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    choice_id: str
    text: str


class RenderedQuestion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: str
    instructions: tuple[str, ...]
    choices: tuple[RenderedChoice, ...] = ()
    required_unit: str | None = None


def render_math_question(
    candidate: MathItemCandidate,
) -> RenderedQuestion:
    """Render only mathematically verified candidates."""
    result = MathVerificationEngine().verify_item(candidate)

    if result.status != "validated":
        raise MathProblemError("Candidate must pass mathematical verification")

    problem = candidate.problem
    solved = solve_problem(problem)
    rules = candidate.rules

    match problem:
        case ArithmeticProblem():
            expression = problem.expression.replace("**", "^").replace("*", "×")
            prompt = f"Evaluate: {expression}"

        case LinearEquationProblem():
            prompt = f"Solve for x: ({problem.a}) × x + ({problem.b}) = {problem.c}"

        case RepresentationConversionProblem():
            prompt = f"Convert {problem.value} to {problem.target_format}."

        case UnitConversionProblem():
            prompt = f"Convert {problem.value} {problem.source_unit} to {problem.target_unit}."

        case _:
            raise MathProblemError("Unsupported problem type")

    instructions = []

    required_format = solved.required_format or rules.required_format

    if rules.rounding_places is not None:
        required_format = required_format or "decimal"

    if required_format is not None:
        instructions.append(f"Give your answer in {required_format} form.")

    if rules.require_simplified_fraction:
        instructions.append("Use the simplest fraction form.")

    if rules.rounding_places is not None:
        instructions.append(f"Round to {rules.rounding_places} decimal places.")

    if candidate.question_type == "multiple_choice":
        instructions.append("Select the correct answer.")

    choices = tuple(
        RenderedChoice(
            choice_id=choice.choice_id,
            text=(
                f"{choice.response.value} {choice.response.unit}"
                if choice.response.unit is not None
                else choice.response.value
            ),
        )
        for choice in candidate.choices
    )

    return RenderedQuestion(
        prompt=prompt,
        instructions=tuple(instructions),
        choices=choices,
        required_unit=solved.unit,
    )


def _canonical_expression(node: ast.AST, source: str) -> list:
    """Normalize an already-verified expression tree."""
    if isinstance(node, ast.Constant):
        token = ast.get_source_segment(source, node)

        if token is None:
            raise MathProblemError("Invalid numeric literal")

        return ["number", str(Fraction(token))]

    if isinstance(node, ast.UnaryOp):
        operand = _canonical_expression(node.operand, source)

        if isinstance(node.op, ast.UAdd):
            return operand

        return ["negative", operand]

    if isinstance(node, ast.BinOp):
        left = _canonical_expression(node.left, source)
        right = _canonical_expression(node.right, source)

        if isinstance(node.op, (ast.Add, ast.Mult)):
            left, right = sorted((left, right), key=json.dumps)

        return [type(node.op).__name__, left, right]

    raise MathProblemError("Unsupported expression")


def math_problem_signature(problem: MathProblem) -> str:
    """Create a stable signature independently of the answer key."""
    solve_problem(problem)

    match problem:
        case ArithmeticProblem():
            source, node = parse_expression(problem.expression)
            canonical = [
                "arithmetic",
                _canonical_expression(node, source),
            ]

        case LinearEquationProblem():
            canonical = [
                "linear_equation",
                str(parse_rational(problem.a)),
                str(parse_rational(problem.b)),
                str(parse_rational(problem.c)),
            ]

        case RepresentationConversionProblem():
            canonical = [
                "representation_conversion",
                str(
                    parse_representation(
                        problem.value,
                        problem.source_format,
                    )
                ),
                problem.source_format,
                problem.target_format,
            ]

        case UnitConversionProblem():
            canonical = [
                "unit_conversion",
                str(parse_rational(problem.value)),
                problem.source_unit,
                problem.target_unit,
            ]

        case _:
            raise MathProblemError("Unsupported problem type")

    payload = json.dumps(
        canonical,
        separators=(",", ":"),
        ensure_ascii=True,
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
