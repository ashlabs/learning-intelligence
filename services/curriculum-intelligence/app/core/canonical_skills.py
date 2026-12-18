"""Controlled canonical skill definitions for mathematics."""

from uuid import NAMESPACE_URL, uuid5

CANONICAL_SKILLS = (
    (
        "MATH-001",
        "Conversion of Fractions, Decimals and Percents",
        "Convert between equivalent fractional, decimal and percentage representations.",
        (47,),
    ),
    (
        "MATH-002",
        "Equation Solving — Two or Fewer Steps",
        "Solve equations requiring one or two algebraic operations to isolate an unknown.",
        (311,),
    ),
    (
        "MATH-003",
        "Addition and Subtraction of Integers",
        "Add and subtract positive and negative integers.",
        (277,),
    ),
    (
        "MATH-004",
        "Addition and Subtraction of Fractions",
        "Add and subtract fractions with common or different denominators.",
        (280,),
    ),
    (
        "MATH-005",
        "Multiplication and Division of Integers",
        "Multiply and divide integers using appropriate sign rules.",
        (279,),
    ),
    (
        "MATH-006",
        "Multiplication and Division of Fractions",
        "Multiply and divide fractions, including simplification of results.",
        (61, 67),
    ),
    (
        "MATH-007",
        "Order of Operations",
        "Evaluate mathematical expressions using the conventional order of operations.",
        (310,),
    ),
    (
        "MATH-008",
        "Unit Conversion",
        "Convert quantities between compatible measurement units using conversion factors.",
        (34,),
    ),
)


def build_skill_definitions() -> list[dict]:
    """Construct stable canonical skill records."""
    return [
        {
            "skill_id": uuid5(
                NAMESPACE_URL,
                f"urn:learning-intelligence:canonical-skill:{code}",
            ),
            "skill_code": code,
            "name": name,
            "description": description,
            "subject": "Mathematics",
            "external_references": {
                "assistments_2009_2010": {
                    "skill_ids": list(external_ids),
                }
            },
        }
        for code, name, description, external_ids in CANONICAL_SKILLS
    ]
