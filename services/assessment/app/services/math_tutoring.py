"""Deterministic progressive mathematics assistance."""

import ast
from math import lcm

from app.models.assistance_event import AssistanceType
from app.schemas.assessment_assistance import AssistanceContent
from app.schemas.math_item import MathItemCandidate
from app.schemas.math_problem import (
    ArithmeticProblem,
    LinearEquationProblem,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.services.math_engine import evaluate_expression, parse_expression
from app.services.math_problem_solver import (
    UNIT_FACTORS,
    parse_rational,
    solve_problem,
)
from app.services.math_verification import MathVerificationEngine

ASSISTANCE_STAGES = (
    AssistanceType.GUIDING_QUESTION,
    AssistanceType.CONCEPTUAL_HINT,
    AssistanceType.PROCEDURAL_HINT,
    AssistanceType.WORKED_EXPLANATION,
)


class TutoringUnavailableError(ValueError):
    """Verified assistance cannot be produced."""


def _arithmetic_hints(skill_code: str) -> tuple[str, str, str]:
    match skill_code:
        case "MATH-004":
            return (
                "What must be true about denominators before adding or subtracting fractions?",
                "Equivalent fractions can use a common denominator.",
                "Find a common denominator, convert the fractions, then combine their numerators.",
            )

        case "MATH-006":
            return (
                "How does the operation affect the two fractions?",
                "Multiply fractions directly. Division uses the reciprocal of the divisor.",
                "If dividing, invert the divisor; then multiply and simplify.",
            )

        case "MATH-003":
            return (
                "How do the signs of the integers affect the operation?",
                "Subtracting an integer is equivalent to adding its opposite.",
                "Rewrite any subtraction as addition of the opposite, then combine the integers.",
            )

        case "MATH-005":
            return (
                "Do the operands have matching or different signs?",
                "Matching signs give a positive product or quotient; different signs give a negative one.",
                "Calculate the result using magnitudes, then apply the appropriate sign.",
            )

        case _:
            return (
                "Which operation should you perform first?",
                "Grouping and operation precedence determine the evaluation order.",
                "Evaluate grouped expressions first, then exponents, multiplication and division, ",
                "followed by addition and subtraction.",
            )


def _representation_hints(
    problem: RepresentationConversionProblem,
) -> tuple[str, str, str]:
    if problem.source_format == "fraction":
        procedure = "Divide the numerator by the denominator."

        if problem.target_format == "percent":
            procedure += " Then multiply by 100 and add the percent sign."

        return (
            "What mathematical operation does the fraction bar represent?",
            "A fraction represents a numerator divided by its denominator.",
            procedure,
        )

    if problem.source_format == "decimal":
        procedure = (
            "Multiply the decimal by 100 and add the percent sign."
            if problem.target_format == "percent"
            else "Write the decimal over a power of ten and simplify the fraction."
        )

        return (
            "What does the requested number representation mean?",
            "Decimals express place value; percentages express parts per hundred.",
            procedure,
        )

    return (
        "What does the word percent mean?",
        "A percentage represents a quantity divided by 100.",
        "Divide the percentage value by 100, then express it in the requested format.",
    )


def _hints(
    candidate: MathItemCandidate,
    skill_code: str,
) -> tuple[str, str, str]:
    problem = candidate.problem

    match problem:
        case ArithmeticProblem():
            return _arithmetic_hints(skill_code)

        case RepresentationConversionProblem():
            return _representation_hints(problem)

        case LinearEquationProblem():
            return (
                "Which inverse operation will help isolate x?",
                "Applying the same operation to both sides preserves equality.",
                f"Subtract ({problem.b}) from both sides, then divide by ({problem.a}).",
            )

        case UnitConversionProblem():
            return (
                f"How are {problem.source_unit} and {problem.target_unit} related?",
                "A conversion factor expresses the same quantity in different units.",
                f"Find the number of {problem.target_unit} per {problem.source_unit}, ",
                "then multiply the given quantity by that factor.",
            )

        case _:
            raise TutoringUnavailableError("Unsupported tutoring problem")


def _arithmetic_steps(problem: ArithmeticProblem) -> list[str]:
    source, root = parse_expression(problem.expression)

    steps = []

    def value(node):
        fragment = ast.get_source_segment(source, node)

        if fragment is None:
            raise TutoringUnavailableError("Invalid expression segment")

        return evaluate_expression(fragment)

    def visit(node):
        for child in ast.iter_child_nodes(node):
            visit(child)

        if not isinstance(node, ast.BinOp):
            return

        result = value(node)
        left = value(node.left)
        right = value(node.right)

        if isinstance(node.op, (ast.Add, ast.Sub)) and (
            left.denominator != 1 or right.denominator != 1
        ):
            denominator = lcm(left.denominator, right.denominator)

            left_numerator = left.numerator * denominator // left.denominator
            right_numerator = right.numerator * denominator // right.denominator

            operator = "+" if isinstance(node.op, ast.Add) else "-"

            steps.append(
                f"Use denominator {denominator}: "
                f"{left_numerator}/{denominator} {operator} "
                f"{right_numerator}/{denominator} = {result}."
            )
        else:
            expression = ast.get_source_segment(source, node)

            if expression is None:
                raise TutoringUnavailableError("Invalid expression segment")

            expression = expression.replace("**", "^").replace("*", "×")

            steps.append(f"{expression} = {result}.")

    visit(root)

    return steps


def _worked_steps(candidate: MathItemCandidate) -> list[str]:
    problem = candidate.problem
    solved = solve_problem(problem)

    match problem:
        case ArithmeticProblem():
            steps = _arithmetic_steps(problem)
            steps.append(f"Exact result: {solved.value}.")

        case LinearEquationProblem():
            a = parse_rational(problem.a)
            b = parse_rational(problem.b)
            c = parse_rational(problem.c)

            remaining = c - b

            steps = [
                f"Subtract ({b}) from both sides: {a}x = {remaining}.",
                f"Divide both sides by ({a}): x = {solved.value}.",
                f"Check: ({a}) × ({solved.value}) + ({b}) = {c}.",
            ]

        case RepresentationConversionProblem():
            steps = [f"The exact value is {solved.value.numerator}/{solved.value.denominator}."]

            if problem.target_format == "percent":
                steps.append(
                    f"Multiply by 100: {solved.value} × 100 = "
                    f"{solved.value * 100}. Express this as a percentage."
                )
            elif problem.target_format == "decimal":
                steps.append(
                    f"Divide {solved.value.numerator} by "
                    f"{solved.value.denominator} to obtain the decimal."
                )
            else:
                steps.append("Express the exact value as a simplified fraction.")

        case UnitConversionProblem():
            ratio = UNIT_FACTORS[problem.source_unit][1] / UNIT_FACTORS[problem.target_unit][1]

            steps = [
                f"1 {problem.source_unit} = {ratio} {problem.target_unit}.",
                f"{problem.value} × ({ratio}) = {solved.value} {problem.target_unit}.",
            ]

        case _:
            raise TutoringUnavailableError("Unsupported tutoring problem")

    if candidate.rules.rounding_places is not None:
        steps.append(f"Round to {candidate.rules.rounding_places} decimal places.")

    return steps


def _verified_answer(candidate: MathItemCandidate) -> str:
    if candidate.question_type == "multiple_choice":
        choice = next(
            choice
            for choice in candidate.choices
            if choice.choice_id == candidate.proposed_correct_choice_id
        )

        answer = choice.response

        value = f"{answer.value} {answer.unit}" if answer.unit is not None else answer.value

        return f"Correct choice: {choice.choice_id} ({value})"

    answer = candidate.proposed_answer

    if answer is None:
        raise TutoringUnavailableError("Verified answer unavailable")

    return (
        f"Answer: {answer.value} {answer.unit}"
        if answer.unit is not None
        else f"Answer: {answer.value}"
    )


def render_math_assistance(
    candidate: MathItemCandidate,
    skill_code: str,
    assistance_type: AssistanceType,
) -> AssistanceContent:
    verification = MathVerificationEngine().verify_item(candidate)

    if verification.status != "validated":
        raise TutoringUnavailableError("Question must be verified")

    if assistance_type not in ASSISTANCE_STAGES:
        raise TutoringUnavailableError("Unsupported assistance stage")

    if assistance_type == AssistanceType.WORKED_EXPLANATION:
        steps = _worked_steps(candidate)
        steps.append(_verified_answer(candidate))

        return AssistanceContent(
            message="Let's work through the solution.",
            steps=tuple(steps),
            reveals_solution=True,
        )

    hints = _hints(candidate, skill_code)

    return AssistanceContent(
        message=hints[ASSISTANCE_STAGES.index(assistance_type)],
    )
