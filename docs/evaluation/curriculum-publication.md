# Curriculum Publication Validation

## Objective

Validate the complete curriculum ingestion lifecycle, from source document extraction through human-reviewed curriculum publication.

## Published Curricula

| Metric | Grade 7 Mathematics | Bennett Mathematics |
|---|---:|---:|
| Status | Approved | Approved |
| Published revision | 15 | 18 |
| Units | 3 | 5 |
| Learning objectives | 8 | 10 |
| Reviewed prerequisites | 8 | 7 |
| Approved direct mappings | 8 | 0 |
| Approved partial mappings | 0 | 3 |
| Unsupported objectives | 0 | 7 |

Both curricula were successfully published on December 16, 2026.

## Lifecycle Validation

- Curriculum readiness validation
- Explicit human review of prerequisite relationships
- Human review of canonical skill mappings
- Revision-controlled lifecycle transitions
- Approval metadata persistence
- Immutable published curriculum revisions
- Published curriculum retrieval
- Historical retention through archival

## Published Data Contract

GET /api/v1/curricula/{curriculum_id}/published

The published representation includes curriculum metadata, learning structure, prerequisites, approved canonical skill mappings, and objective resolution statuses.

Proposed and rejected mappings are excluded.

## Downstream Learning Eligibility

The Grade 7 curriculum provides eight objectives with approved direct canonical skill mappings for learner intelligence.

Bennett contains three partial mappings and seven unsupported objectives. These do not qualify for direct objective-level mastery inference.

## Limitations

- Canonical skill coverage is limited to eight mathematics skills.
- AI-generated curriculum content requires human review.
- Learner-association authorization will be established during downstream service integration.
- Live publication was validated through service-layer operations. HTTP behavior is covered separately by integration tests.

## Conclusion

Both MVP curricula successfully completed the ingestion, review, approval and publication lifecycle.

The Curriculum Intelligence Service is ready for downstream service integration.