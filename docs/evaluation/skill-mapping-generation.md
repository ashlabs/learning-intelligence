# Canonical Skill Mapping Evaluation

## Objective

Evaluate LLM-assisted mapping of curriculum learning objectives to the eight supported canonical mathematics skills.

## Configuration

- Provider: Ollama
- Model: gemma4:12b-mlx
- Temperature: 0
- Seed: 42
- Batch size: 10 objectives
- Maximum corrective retries: 2

## Evaluation Method

Expected skill mappings, alignment types, and resolution statuses were established before inspecting generated results.

Two curricula were evaluated:

- Grade 7 Mathematics - Ingestion Test: 8 objectives
- Bennett Mathematics - Integration Test: 10 objectives

Precision and recall were calculated using objective-skill pairs.
Alignment agreement was evaluated separately for matched pairs.
Resolution accuracy was calculated across all objectives.

## Results

| Metric | Grade 7 | Bennett | Combined |
|---|---:|---:|---:|
| Objectives | 8 | 10 | 18 |
| Expected mappings | 8 | 3 | 11 |
| Generated mappings | 8 | 3 | 11 |
| Correct mappings | 8 | 3 | 11 |
| Precision | 100% | 100% | 100% |
| Recall | 100% | 100% | 100% |
| F1 | 1.00 | 1.00 | 1.00 |
| Alignment agreement | 100% | 33.3% | 81.8% |
| Resolution accuracy | 100% | 100% | 100% |
| Correctly unsupported objectives | 0 | 7 | 7 |

No additional or missing objective-skill pairs were observed.

## Alignment Disagreements

| Curriculum | Objective | Skill | Expected | Generated |
|---|---|---|---|---|
| Bennett | Percents | MATH-001 | Partial | Direct |
| Bennett | Equations and Inequalities | MATH-002 | Partial | Direct |

The model correctly identified the corresponding skills but overestimated the alignment between the broader curriculum objectives and the narrower canonical skill definitions.

## Generation Performance

| Metric | Grade 7 | Bennett |
|---|---:|---:|
| Model calls | 1 | 1 |
| Corrective retries | 0 | 0 |
| Input tokens | 1365 | 1601 |
| Output tokens | 1087 | 1022 |
| Duration (seconds) | 38.66 | 34.15 |
| Processing status | Succeeded | Succeeded |

Both jobs completed successfully through the asynchronous curriculum processing worker.

## Human Review and Safety

Generated mappings remain proposed until explicitly reviewed.

Objective resolution statuses remain pending regardless of the model's suggested resolution.

Only approved direct mappings qualify for direct objective-level learner mastery inference. Partial and supporting mappings do not establish full objective mastery.

Reviewed mappings and resolution decisions are protected from subsequent automated regeneration.

## Limitations

- Evaluation covers only 18 objectives and eight canonical skills.
- The evaluation does not establish generalization across subjects or substantially different curricula.
- Alignment classification remains susceptible to scope overestimation.
- Both live evaluations used a single generation batch.
- Human review remains mandatory.

## Conclusion

Canonical skill mapping is accepted for MVP integration.

The model demonstrated accurate skill identification and appropriate avoidance of unsupported mappings within the evaluation set. Human review safeguards address the observed alignment classification limitations.