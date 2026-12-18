# Learning Pace Intelligence — Model Evaluation v1.0

## Objective

Predict the probability of first operational criterion attainment within three and five additional eligible practice opportunities.

Criterion attainment is defined as three consecutive independent, correct, distinct-item responses. It is not certified mastery or a prediction of elapsed calendar time.

## Dataset

ASSISTments 2009–2010 Skill Builder dataset: skill_builder_data_corrected_collapsed.csv.

- Original interactions: 346,860
- Selected original interactions: 80,454
- Clean interactions: 79,110
- Clean learners: 2,581
- Clean learner-skill histories: 7,260
- Eligible opportunities: 69,703
- Histories attaining criterion: 4,509

Dataset skill identifiers were verified against source skill names. Incorrect external references from preliminary feasibility work were corrected before model development.

| Canonical skill | ASSISTments skill ID |
|---|---|
| MATH-001 | 47 |
| MATH-002 | 311 |
| MATH-003 | 277 |
| MATH-004 | 280 |
| MATH-005 | 279 |
| MATH-006 | 61, 67 |
| MATH-007 | 310 |
| MATH-008 | 34 |

MATH-008 was excluded from predictive modeling due to insufficient clean historical evidence.

## Methodology

Historical interactions were reconstructed chronologically. Incomplete histories and histories affected by original multi-skill interactions were excluded.

Eligible evidence requires a first-encounter original problem and a valid independently attempted response. Repeated, assisted and invalid responses interrupt the criterion streak.

Prediction examples contain only information available at the prediction boundary, with at least three eligible opportunities and no previous criterion attainment.

Unknown future outcomes are excluded from supervised labels, not treated as negative examples.

## Training data

- Prediction examples: 12,482
- Learners: 1,731
- Training learners: 1,211
- Validation learners: 259
- Test learners: 261
- Partitioning seed: 42

Partitions are learner-disjoint across all skills and horizons.

Unknown outcome rates were 15.17% for horizon 3 and 20.65% for horizon 5.

## Model selection

The model uses two conditional probability heads to guarantee that the five-opportunity probability is at least as large as the three-opportunity probability.

| Candidate | Mean validation Brier score |
|---|---:|
| Global attainment rate | 0.2244 |
| Skill and streak baseline | 0.1888 |
| Logistic regression | 0.1810 |
| Gradient boosting | 0.1797 |

Gradient boosting was selected before held-out evaluation.

## Final held-out evaluation

| Metric | Horizon 3 | Horizon 5 |
|---|---:|---:|
| Known outcome examples | 1,745 | 1,632 |
| Strong baseline Brier score | 0.2076 | 0.1865 |
| Model Brier score | 0.2000 | 0.1774 |
| ROC-AUC | 0.7602 | 0.7600 |
| Log loss | 0.5858 | 0.5301 |
| Calibration error | 0.0166 | 0.0196 |

The model improved Brier score by 3.7% and 4.9% at the respective horizons against the strong statistical baseline.

Thirteen of fourteen skill-horizon combinations showed improvement against the baseline.

All seven candidate skills passed the predefined release criteria.

## Limitations

- Historical first-response evidence approximates independent assessment evidence but does not establish exact equivalence.
- Incomplete follow-up may introduce informative censoring bias.
- Repeated prediction snapshots from a learner are correlated.
- The statistical baseline demonstrated slightly better aggregate calibration on the test partition.
- Skill-level sample sizes vary.
- Historical performance does not establish effectiveness on Learning Intelligence users or generated assessment items.
- The model does not predict calendar time or certify mastery.

## Model release

Version: learning-pace-1.0.0

Supported skills: MATH-001 through MATH-007.

The evaluated model, feature schema, dependency versions, dataset provenance, checksums and detailed evaluation metrics are preserved in ml/learning_pace/releases/1.0.0/.

Reproducible preparation, training and evaluation scripts are maintained under ml/learning_pace/.

## References

ASSISTments. 2009–2010 Skill Builder dataset.
https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010

Feng, M., Heffernan, N. T., & Koedinger, K. R. (2009). Addressing the assessment challenge in an intelligent tutoring system that tutors as it assesses. User Modeling and
User-Adapted Interaction, 19, 243–266.