# Prerequisite Generation Evaluation

## Implementation

Phase 8.10 implemented:

- Structured LLM prerequisite generation.
- Batched objectives with global curriculum context.
- Deterministic graph and source reference validation.
- Bounded corrective retries and cycle resolution.
- Asynchronous generation and atomic persistence.
- Human review and editing with provenance preservation.
- Revision control and generation conflict handling.

## Evaluation Configuration

- Model: gemma4:12b-mlx
- Provider: Ollama
- Temperature: 0
- Seed: 42
- Context window: 16384 tokens
- Default batch size: 10 objectives

## Live Generation Results

| Metric | Bennett | Grade 7 Ingestion Test |
|---|---:|---:|
| Objectives | 10 | 8 |
| Relationships | 6 | 9 |
| Required | 3 | 5 |
| Recommended | 3 | 4 |
| Inferred | 6 | 9 |
| Model calls | 1 | 1 |
| Corrective retries | 0 | 0 |
| Input tokens | 3289 | 1541 |
| Output tokens | 793 | 894 |
| Duration (seconds) | 18.36 | 13.82 |

Both generation operations completed successfully and persisted structurally valid prerequisite graphs.

## Educational Evaluation

Provisional reference relationships were established before inspecting the generated relationships.

| Metric | Bennett | Grade 7 | Combined |
|---|---:|---:|---:|
| Reference relationships | 6 | 10 | 16 |
| Generated relationships | 6 | 9 | 15 |
| Matched relationships | 4 | 5 | 9 |
| Precision | 66.67% | 55.56% | 60.00% |
| Recall | 66.67% | 50.00% | 56.25% |
| F1 | 66.67% | 52.63% | 58.06% |
| Dependency type agreement | 75% | 60% | 66.67% |

Some additional relationships were educationally reasonable.
Some missing direct dependencies were represented indirectly.

The reference graphs represent provisional educational judgments, not authoritative ground truth.

## Multi-Batch Evaluation

The Grade 7 curriculum was additionally evaluated with a batch size of four objectives.

- Objectives evaluated: 8
- Generated relationships: 11
- Model calls: 2
- Duration: 23.37 seconds
- Successful structural validation
- No corrective retries
- No database writes

Relationship counts differed from single-batch generation, demonstrating sensitivity to batching configuration.

## Ingestion Robustness Improvements

Live Grade 7 ingestion exposed redundant source attribution omissions during unit inventory generation.

Deterministic reconciliation was extended to restore:

- Parent unit segment references.
- Topic segment references.
- Unambiguous topic heading evidence.
- Unambiguous concept fragment evidence.

Existing validation requirements were preserved.

The subsequent live structure generation completed successfully.

## Limitations

- Educational validity requires human review.
- All live generated relationships were inferred.
- Explicit provenance was covered through automated tests but not demonstrated during live inference.
- Multi-batch inference was structurally evaluated but not independently scored for educational quality.
- The Grade 7 ingestion test contained eight objectives. The original 88-objective curriculum was not evaluated in this phase.

## Conclusion

Prerequisite generation is suitable as a human-reviewed curriculum authoring capability.

Generated dependencies must be reviewed before they are used to make mandatory learner readiness decisions.

## Database Schema Upgrade

Phase 8.10 introduces a mandatory provenance_type field on the prerequisites table.

New databases receive this field through SQLAlchemy metadata initialization. Existing databases require a targeted schema upgrade because create_all() does not modify existing tables.

For existing databases where the column is absent and the prerequisites table is empty, execute:

```sql
BEGIN;

ALTER TABLE curriculum_intelligence.prerequisites
    ADD COLUMN provenance_type VARCHAR(8) NOT NULL,
    ADD CONSTRAINT ck_prerequisites_prerequisite_provenance_type
        CHECK (provenance_type IN ('explicit', 'inferred', 'manual'));

COMMIT;
```

Apply the upgrade to development and integration test databases as appropriate.

Do not reapply the upgrade if the column already exists. If prerequisite records already exist without provenance, establish their provenance through a reviewed backfill before applying the mandatory constraint.

## Regression Verification

- Previous baseline: 317 passing tests
- Prerequisite implementation: 84 additional tests
- Ingestion reconciliation: 5 additional tests
- Final result: 406 passing tests in 3.09 seconds
- Ruff linting and formatting: passed