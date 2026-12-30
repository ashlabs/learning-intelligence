# School demo feedback and formative comparison

This demonstration protocol belongs to the school-demo-readiness refinement.
It is not an additional completed academic evaluation or evidence of effectiveness.
Use synthetic learner profiles and consenting adult demo evaluators before submission.

## Structured demo feedback

Each persona includes an optional **Demo feedback** panel. An evaluator can rate ease
of use and perceived usefulness on a five-point scale and choose one main issue category.
Download the JSON locally and share it voluntarily with the demo facilitator.

The export contains a schema version, perspective, two ratings and an issue category.
It does not contain names, account IDs, learner IDs, class or institution IDs, free text,
timestamps or learning records. No feedback is sent to the application's backend.
A small group may still make someone's perspective identifiable; do not claim anonymity.
Do not commit exports, real school files, private learner data or credentials to the repository.

For a demo review, tally the number of received files (not unique people), rating distributions
and issue categories by perspective. Multiple exports are possible and are not deduplicated.

## Paired formative checks

1. In an authorized class, choose one approved mathematics curriculum revision.
2. Assign a baseline skill check to a synthetic learner. Complete it independently.
3. Close the baseline check. Record its coverage, then practice or study selected skills.
4. Assign and complete a new follow-up check for the same curriculum revision and learner.
5. Close the follow-up and expand **Compare formative checks** in the class dashboard.

A check records the first qualifying verified independent standard diagnostic response
for each assigned objective and skill during its assignment window. Ordinary diagnostic
activity can qualify; these are formative checks, not controlled examinations.

Comparison requires distinct, closed, non-overlapping checks from the same learner,
context, association and revision. Only identical objective, canonical-skill and alignment
pairs with a checked response in both and no pending evidence synchronization are included.
Direct and related mappings are reported separately. Unassessed and pending targets are
excluded rather than treated as wrong. The UI reports paired coverage, baseline and follow-up
correct counts, and counts of changes in correctness.

## Interpretation and limitations

- Paired correct-response counts are descriptive indicators, not full objective mastery,
  standardized scores, guaranteed attainment, predictions or causal impact estimates.
- The backend retains canonical skill practice-goal attainment under its existing criterion
  of three consecutive eligible independent correct responses. This is not a mastery score.
- Predictive outputs concern attainment within three and five eligible practice opportunities.
  Study sessions, elapsed time, assisted responses and unverified questions are not proxies.
- Question availability may differ between checks; compare only paired targets and report
  coverage. Different verified questions are not necessarily psychometrically equivalent.
- Feedback reflects perceptions, not measured learning effectiveness.
- A formal trial would require institutional approval, appropriate guardian consent and
  student assent, a privacy and safeguarding review, a prespecified evaluation design,
  sufficient sample size and a defensible analysis. Defer this until after submission.
