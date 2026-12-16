"""Register all curriculum persistence models for schema initialization."""

from app.models.canonical_skill import CanonicalSkill
from app.models.curriculum import Curriculum
from app.models.curriculum_association import CurriculumAssociation
from app.models.curriculum_processing_job import CurriculumProcessingJob
from app.models.curriculum_source import CurriculumSource
from app.models.learning_objective import LearningObjective
from app.models.prerequisite import Prerequisite
from app.models.skill_mapping import SkillMapping
from app.models.topic import Topic
from app.models.unit import Unit

__all__ = [
    "CanonicalSkill",
    "Curriculum",
    "CurriculumAssociation",
    "CurriculumProcessingJob",
    "CurriculumSource",
    "LearningObjective",
    "Prerequisite",
    "SkillMapping",
    "Topic",
    "Unit",
]
