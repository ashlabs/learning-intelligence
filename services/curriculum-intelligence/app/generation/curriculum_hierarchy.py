"""Document-level curriculum hierarchy identification."""

from app.core.config import CurriculumGenerationSettings
from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.hierarchy_reconciliation import reconcile_hierarchy
from app.generation.hierarchy_validation import validate_hierarchy
from app.generation.recovery import generate_with_validation
from app.generation.validation import CurriculumValidationError
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMProvider,
)
from app.prompts.curriculum_hierarchy import (
    HIERARCHY_SYSTEM_PROMPT,
    build_hierarchy_prompt,
)
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import FragmentDisposition


class CurriculumHierarchyIdentifier:
    """Identify curriculum units and assign classified source evidence."""

    def __init__(
        self,
        provider: LLMProvider,
        settings: CurriculumGenerationSettings,
    ):
        self.provider = provider
        self.settings = settings
        self.diagnostics: list[dict] = []

    def identify(
        self,
        fragments: list[NormalizedFragment],
        dispositions: list[FragmentDisposition],
    ) -> GenerationResult:
        """Generate and validate the document-level hierarchy."""

        self.diagnostics = []

        fragment_ids = [fragment.fragment_id for fragment in fragments]

        disposition_ids = [disposition.fragment_id for disposition in dispositions]

        if not fragment_ids:
            raise CurriculumValidationError("No source fragments supplied")

        if len(fragment_ids) != len(set(fragment_ids)):
            raise CurriculumValidationError("Duplicate source fragment identifiers")

        if len(disposition_ids) != len(set(disposition_ids)):
            raise CurriculumValidationError("Duplicate classification identifiers")

        if set(fragment_ids) != set(disposition_ids):
            raise CurriculumValidationError("Incomplete or invalid source classification")

        if not any(
            disposition.classification in {"educational_concept", "structural_heading"}
            for disposition in dispositions
        ):
            raise CurriculumValidationError("No academic content identified")

        return generate_with_validation(
            provider=self.provider,
            request=GenerationRequest(
                system_prompt=HIERARCHY_SYSTEM_PROMPT,
                user_prompt=build_hierarchy_prompt(
                    fragments,
                    dispositions,
                ),
                response_schema=CurriculumHierarchy,
                temperature=self.settings.temperature,
                max_output_tokens=self.settings.max_output_tokens,
                seed=self.settings.seed,
            ),
            validator=lambda output: validate_hierarchy(
                CurriculumHierarchy.model_validate(output.model_dump()),
                dispositions,
            ),
            max_corrective_retries=(self.settings.max_corrective_retries),
            diagnostics=self.diagnostics,
            stage="hierarchy-identification",
            reconciler=reconcile_hierarchy,
        )
