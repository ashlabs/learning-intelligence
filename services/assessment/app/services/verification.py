"""Common contracts for subject-specific verification engines."""

from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar


@dataclass(frozen=True, slots=True)
class ItemVerificationResult:
    status: Literal["validated", "rejected"]
    reason: str


@dataclass(frozen=True, slots=True)
class GradeResult:
    status: Literal["verified", "invalid", "unverifiable"]
    is_correct: bool | None
    reason: str


CandidateT_contra = TypeVar("CandidateT_contra", contravariant=True)
ResponseT_contra = TypeVar("ResponseT_contra", contravariant=True)


class VerificationEngine(Protocol[CandidateT_contra, ResponseT_contra]):
    def verify_item(self, candidate: CandidateT_contra) -> ItemVerificationResult: ...

    def grade(self, candidate: CandidateT_contra, response: ResponseT_contra) -> GradeResult: ...
