# Curriculum Structure Integration Evaluation

## Objective

Validate end-to-end asynchronous curriculum generation, persistence, retrieval, source traceability, and human-reviewed editing through the deployed Curriculum Intelligence Service.

## Evaluation Environment

- Date: 2026-12-15
- Deployment: Docker Compose
- Model: gemma4:12b-mlx
- Generation pipeline: V4
- Curriculum: Bennett Middle School Grade 7 Mathematics

## Results

| Metric | Result |
|---|---:|
| Extracted segments | 4 |
| Extracted characters | 7,841 |
| Normalized fragments | 125 |
| Generated units | 5 |
| Generated topics | 10 |
| Learning objectives | 10 |
| Success criteria | 34 |
| Model calls | 15 |
| Failed model calls | 0 |
| Corrective retries | 0 |
| Valid page-level source references | 25/25 |
| Preserved entity identifiers after editing | 25/25 |
| Final draft revision | 4 |
| Generation duration | 481.98 seconds |
| Regression tests passed | 317 |

## Findings

- All source units and chapters were preserved.
- Administrative content was excluded from the generated hierarchy.
- All learning objectives were identified as inferred content.
- Generated structures were successfully persisted and retrieved.
- Human-reviewed corrections preserved entity identifiers.
- Revision control operated as designed.

## Limitations

- Generation latency was 3.44 times higher than the previous standalone V4 evaluation.
- UUID-prefixed model-facing identifiers increased token consumption.
- The remaining inference throughput difference is unexplained.
- Some generated educational content requires semantic correction.
- Sparse source documents limit objective specificity.

## Deferred Improvements

- Compact model-facing identifiers.
- Generation latency optimization.
- Improved success criteria specificity and mathematical accuracy.
- Incremental generation progress reporting.

## Conclusion

The integrated curriculum structure generation and editing workflow satisfies the current functional requirements.

Generated content remains a reviewable draft and requires human approval before downstream educational use.