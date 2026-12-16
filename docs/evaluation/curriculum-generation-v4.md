# Curriculum Generation V4 — Evaluation

## Architecture

The generation pipeline consists of:

1. Source fragment extraction and normalization.
2. Bounded fragment classification.
3. Curriculum hierarchy identification.
4. Unit-level inventory generation.
5. Deterministic reconciliation and validation.
6. Learning objective and success criteria generation.

## Evaluation Results

Model: gemma4:12b-mlx

| Metric | Math 7 | Bennett |
|---|---:|---:|
| Experiment | EXP-CI-14E | EXP-CI-14G |
| Source fragments | 176 | 125 |
| Units | 8 | 5 |
| Topics | 46 | 10 |
| Source concepts | 88 | 10 |
| Learning objectives | 88 | 10 |
| Success criteria | 229 | 30 |
| Inventory concept coverage | 100% | 100% |
| Reference validity | 100% | 100% |
| Successful model calls | 22 | 15 |
| Corrective retries | 1 | 0 |
| Execution time (seconds) | 481.82 | 140.10 |

## Engineering Improvements

- Bounded generation reduces output context limitations.
- Fragment accountability prevents silent source omissions.
- Hierarchy validation preserves academic structure.
- Deterministic reconciliation repairs evidence bookkeeping.
- Corrective retries recover from validation failures.
- Recorded-response regression tests enable offline verification.

## Known Limitations

- Structural validation does not guarantee semantic correctness.
- Scope restrictions may be incorrectly associated with concepts.
- Generated objectives may contain unsupported elaborations.
- Explicit and inferred derivation labels may be inaccurate.
- Sparse curricula provide limited evidence for detailed objectives.
- Generalization beyond the two evaluated curricula remains unverified.

## Acceptance Decision

V4 is accepted as the default curriculum draft generation pipeline.

Human review and approval are mandatory before generated curricula
can be used for learning activities.

V2 and V3 are retained for experimental reproducibility.