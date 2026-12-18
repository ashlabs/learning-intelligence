# Learner Intelligence Integration Evaluation

## Implementation

Learner Intelligence collects verified learning interactions, maintains canonical skill evidence, and reconstructs deterministic learner-skill progress.

Predictive Intelligence independently serves the evaluated learning-pace model, `learning-pace-1.0.0`.

Predictions are generated on demand from aggregated evidence features and correlated with the learner-skill state revision. Learner identifiers are not sent to Predictive Intelligence.

See [Learning Pace Model Evaluation](learning-pace-model.md) for training methodology, model selection, held-out evaluation, release criteria, and limitations.

## End-to-End Validation

Synthetic interactions were submitted for MATH-007 through the authenticated Assessment service integration.

| Validation | Result |
|---|---|
| Cold-start abstention | Pass |
| Unauthenticated access rejection | Pass |
| Insufficient evidence abstention | Pass |
| Prediction from persisted evidence | Pass |
| Updated evidence and state revision correlation | Pass |
| Descriptive fallback during model outage | Pass |
| Model service recovery | Pass |
| Repeated-item exclusion | Pass |
| Assisted-evidence exclusion | Pass |
| First criterion attainment | Pass |
| Historical criterion preservation | Pass |

### Observed Predictions

| Horizon | Initial prediction | Updated prediction |
|---|---:|---:|
| Within 3 eligible opportunities | 0.6554 | 0.8303 |
| Within 5 eligible opportunities | 0.8242 | 0.9239 |

The prediction changed following additional eligible evidence. Following criterion attainment, further learning-pace prediction was suppressed.

## Deployment and Security

A fresh Keycloak realm was imported into an isolated container. Signed service-account tokens were obtained and validated for:

- Assessment Service to Learner Intelligence.
- Learner Intelligence to Predictive Intelligence.

Issuer, audience, authorized party and required client roles were validated.

## Canonical Skill Alignment

ASSISTments metadata was corrected to match the source skill identifiers verified during model development.

Existing canonical skill UUIDs, curriculum relationships and published revisions were preserved.

Predictive coverage includes MATH-001 through MATH-007. MATH-008 retains descriptive progress tracking but does not receive predictive estimates.

Partial curriculum mappings contribute explicitly attributed skill evidence but do not establish full objective mastery.

## Regression Testing

| Component | Result |
|---|---|
| Identity and Profile | 272 passed |
| Curriculum Intelligence | 503 passed |
| Learner Intelligence | 115 passed |
| Predictive Intelligence | Passed |
| Offline ML tests | 19 tests |
| Fresh realm authorization | Passed |

## Limitations

End-to-end validation used synthetic learner interactions. It establishes operational integration, security, evidence processing and service resilience, not predictive effectiveness for real learners.

The model estimates criterion attainment within eligible practice opportunities, not calendar time or certified objective mastery.

Live learner evaluation and controlled model retraining remain future work.