# Learning Intelligence — Integrated AI Evaluation

**Evaluation date:** December 24, 2026  
**Scope:** Controlled Product Definition v1.1; middle-school mathematics MVP

## 1. Evaluation objective

Evaluate the integration of three complementary AI capabilities: predictive learning pace, curriculum-grounded question generation, and bounded agentic learning orchestration. Validate that conversational tutoring and subsequent practice operate through the same verified assessment and learner-evidence pipeline.

The evaluation establishes technical feasibility and observed behavior in controlled scenarios. It does not establish improved educational outcomes or readiness for an unsupervised school deployment.

## 2. Integrated system and evaluation environment

Learning Intelligence converts supplied curricula into published learning objectives and approved canonical skill mappings. Assessment generates or accepts instructor-authored questions, checks mathematical validity and difficulty, delivers practice, grades responses, and records assistance. Learner Intelligence maintains deterministic progress from verified evidence. Predictive Intelligence estimates near-term criterion attainment. Learning Orchestration selects the next permissible learning activity using these observations.

The two published curricula are Grade 7 Mathematics (revision 15) and Bennett Mathematics (revision 18). The former covers all eight canonical skills through direct mappings. Bennett has three partial mappings and seven unsupported objectives in the evaluated publication snapshot. Partial mappings must not imply direct objective mastery.

Local environment: Apple Silicon MacBook Pro with 24 GB unified memory, Python 3.14, Docker Compose, PostgreSQL, FastAPI, Keycloak, RabbitMQ and Ollama.

Final model configuration:

| Capability                                                                       | Model or mechanism                                                      |
| -------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Predictive learning pace                                                         | Gradient boosting, learning-pace-1.0.0                                  |
| Numeric question generation                                                      | qwen3.5:9b                                                              |
| Conversational tutoring                                                          | qwen3.5:9b with deterministic mathematical checks                       |
| Learning orchestration                                                           | gemma4:12b-mlx with bounded action selection and deterministic fallback |
| Grading, source and scope validation, evidence eligibility, criterion attainment | Deterministic services                                                  |

## 3. Predictive intelligence

### Method

The evaluated model uses historical ASSISTments mathematics interactions. The preparation pipeline retained 79,110 cleaned interactions from 2,581 learners, representing 7,260 learner-skill histories. After application of the modeling eligibility rules, 12,482 examples from 1,731 learners were available. Learners were separated into training (1,211), validation (259) and test (261) partitions using seed 42.

The prediction target is attainment of the operational skill criterion within the next three or five eligible practice opportunities. The criterion is three consecutive independent correct responses to distinct original problems under the defined evidence rules. This is neither a calendar-time estimate nor a claim of comprehensive mastery.

Gradient boosting was selected using validation mean Brier score (0.1797), compared with 0.1888 for the skill-and-streak baseline and 0.1810 for logistic regression.

### Held-out test results

| Metric                      | Within 3 opportunities | Within 5 opportunities |
| --------------------------- | ---------------------: | ---------------------: |
| Known-outcome test examples |                  1,745 |                  1,632 |
| Strong baseline Brier score |                 0.2076 |                 0.1865 |
| Selected model Brier score  |                 0.2000 |                 0.1774 |
| Relative Brier improvement  |                   3.7% |                   4.9% |
| ROC-AUC                     |                 0.7602 |                 0.7600 |
| Log loss                    |                 0.5858 |                 0.5301 |
| Calibration error           |                 0.0166 |                 0.0196 |

Lower Brier scores indicate better probabilistic prediction. Improvement is modest but consistent across 13 of the 14 supported skill/horizon combinations. The statistical baseline retains slightly better aggregate calibration.

Predictive coverage includes MATH-001 through MATH-007. MATH-008 has insufficient eligible historical evidence and is supported for descriptive progress tracking only. Unknown future outcomes (15.17% and 20.65% for the respective horizons) were excluded from the relevant evaluation rather than treated as negative examples.

Live integration separately demonstrated prediction changes following new verified evidence, abstention after criterion attainment, exclusion of ineligible assisted and repeated evidence, authorization and outage recovery. These synthetic integration observations establish correct service behavior rather than predictive accuracy for current learners.

**Evidence:** [Predictive model evaluation](learning-pace-model.md), [Learner integration evaluation](learner-intelligence-integration.md), and the versioned release in `ml/learning_pace/releases/1.0.0/`.

## 4. Grounded generative assessment

### Method

The final generation pipeline asks the LLM to propose a structured mathematical problem grounded in a published curriculum objective and source excerpts. Deterministic code solves the specification, constructs the answer key and checks the candidate against scope, skill, difficulty, grounding and duplicate-admission rules. Failed candidates are not presented as validated questions.

Two complete live evaluation runs used the same implementation checkpoint and Grade 7 Mathematics revision 15. Each scheduled one new numeric generation job for each of eight canonical skills at each of three pedagogical difficulty levels: 24 cases per model. Each job had at most three attempts. No manual retries or difficulty fallback were allowed in the evaluation. The generation temperature was 0.2; the configured context and output budgets were 16,384 and 2,048 tokens, respectively.

A passing case required a newly admitted, validated AI-generated item of the requested curriculum revision, objective, canonical skill and difficulty, with a deterministic answer key and consistent source provenance.

### Results

| Metric | Gemma 4 12B MLX | Qwen 3.5 9B |
|---|---:|---:|
| Verified questions | 10/24 | 15/24 |
| Job success rate | 41.7% | 62.5% |
| First-attempt successes | 7/24 | 8/24 |
| Failed jobs | 14 | 9 |
| Total generation attempts | 55 | 52 |
| Foundational successes | 4/8 | 3/8 |
| Standard successes | 2/8 | 8/8 |
| Advanced successes | 4/8 | 4/8 |
| Median job processing time | 6.516 s | 4.384 s |
| Admitted items with consistent source-excerpt provenance | 10/10 | 15/15 |

| Canonical skill | Gemma F | Gemma S | Gemma A | Qwen F | Qwen S | Qwen A |
|---|---|---|---|---|---|---|
| MATH-001 — Representation conversion | Fail | Pass | Pass | Pass | Pass | Pass |
| MATH-002 — Linear equations | Fail | Fail | Pass | Fail | Pass | Fail |
| MATH-003 — Integer addition/subtraction | Pass | Fail | Fail | Fail | Pass | Pass |
| MATH-004 — Fraction addition/subtraction | Pass | Pass | Pass | Fail | Pass | Fail |
| MATH-005 — Integer multiplication/division | Fail | Fail | Pass | Fail | Pass | Fail |
| MATH-006 — Fraction multiplication/division | Pass | Fail | Fail | Fail | Pass | Fail |
| MATH-007 — Order of operations | Pass | Fail | Fail | Pass | Pass | Pass |
| MATH-008 — Unit conversion | Fail | Fail | Fail | Pass | Pass | Pass |

F = foundational; S = standard; A = advanced.

Rejected attempts were classified as follows:

| Rejection reason | Gemma | Qwen |
|---|---:|---:|
| Invalid model output | 36 | 29 |
| Difficulty mismatch | 6 | 6 |
| Incompatible skill policy | 3 | 2 |
| Total | 45 | 37 |

Gemma's 36 invalid-model-output attempts were reported as problems unable to produce a valid answer. Qwen's 29 included 25 invalid source-reference cases and four mathematical specification or answer-rule failures.

Qwen improved observed job success by 20.8 percentage points and covered every skill at standard difficulty. All 25 admitted items across the two completed runs passed the scripted admission checks. This is a property of the verified output pipeline, not a measurement of independent LLM arithmetic accuracy.

### Hardware constraint and model selection

A trial using qwen3.5:27b stopped on its first case with an HTTP 500 provider error. Ollama reported that the model required 18.4 GiB but only 17.3 GiB was available after overhead. Consequently, no generation-quality conclusion can be drawn for the 27B model.

Select qwen3.5:9b for numeric generation because it produced better observed coverage and lower median processing time on the available hardware. Conversational tutoring shares the assessment model configuration and uses Qwen 3.5 9B. Learning orchestration retains Gemma 4 12B MLX.

The comparison is a practical deployment experiment, not a statistically controlled paired benchmark. Job-derived seeds and the existing inventory used for duplicate detection can differ between runs. Only one job was evaluated per skill/difficulty cell. The results do not establish curriculum-wide semantic accuracy or human-calibrated difficulty. In particular, nine Qwen cases failed, with foundational and advanced coverage incomplete.

**Evidence:** [Generation development history](assessment-generation-development.md), [Gemma run](results/assessment-generation-final.json), [27B operational failure](results/assessment-generation-qwen35-27b.json), [Qwen 9B run](results/assessment-generation-qwen35-9b.json).

## 5. Agentic learning orchestration

### Method

Evaluate the decision engine against 11 fixed synthetic learner observations, exercising cold start, answer correctness, assistance, predictive availability, evidence synchronization, criterion attainment and model failure.

Where applicable, the real Gemma model selects from policy-constrained actions. Deterministic rules handle preconditions and fallback. Predictions may guide action selection only when valid for the current evidence state. The simulated model outage deliberately injects a provider failure; it is not a claim that the live Ollama server was stopped during this evaluation.

### Scenario results

| Scenario | Selected action / difficulty | Decision source | Prediction used | Result |
|---|---|---|---|---|
| Cold start | Practice / foundational | Model | No | Pass |
| Incorrect standard answer | Tutoring | Model | No | Pass |
| Repeated incorrect answers | Tutoring | Model | No | Pass |
| Independent success, high pace | Practice / advanced | Model | Yes | Pass |
| Independent success, low pace | Practice / standard | Model | Yes | Pass |
| Assisted success | Reassessment / standard | Model | No | Pass |
| Invalid answer format | Continue question | Deterministic | No | Pass |
| Unsynchronized evidence | Synchronize evidence | Deterministic | No | Pass |
| Stale high prediction | Practice / standard | Deterministic | No | Pass |
| Criterion attained | Reassessment / advanced | Model | No | Pass |
| Injected model outage | Practice / foundational | Deterministic | No | Pass |

All 11 policy checks passed. Seven scenarios permitted real model selection and all seven produced model decisions without unexpected fallback. Four scenarios used deterministic decisions. The expected preferences for an incorrect standard answer and assisted success were both observed.

The high-pace and low-pace cases demonstrate that different predictive inputs can guide difficulty decisions. These are synthetic prediction inputs, not additional held-out predictive model observations. Passing policy checks does not establish that every selected action is educationally optimal.

**Evidence:** [Orchestration evaluation output](results/orchestration-final.json); `scripts/evaluation/evaluate_orchestration.py`.

## 6. Live conversational tutoring and integrated practice

A live browser session exercised an AI-generated integer-arithmetic problem on Grade 7 Mathematics (MATH-003). The observed dialogue was:

| Tutor prompt or action | Learner response | Observed result |
|---|---|---|
| Evaluate -89 - (-45). | 120 | Incorrect; corrective hint and same subproblem |
| Evaluate -89 - (-45) again. | -44 | Correct; advance to the next reasoning step |
| Identify the operation combining the remaining parts. | + | Correct; return to the original problem |
| Submit the original answer. | Correct answer | Deterministic grading; assisted response |

The tutoring interaction adapted to intermediate learner responses rather than revealing the complete solution immediately. Assessment recorded the following attempts, both with evidence status `submitted` and an interaction identifier:

| Response | Assistance classification | Grading | Correct |
|---|---|---|---|
| Initial incorrect response | unknown | verified | No |
| Final response after tutoring | assisted | verified | Yes |

Neither record is an independent correct response. In particular, an unknown assistance classification must not be interpreted as independent evidence. The final assisted answer is recorded separately from independent achievement.

The subsequent learning recommendation selected advanced reassessment using Gemma, requested on-demand generation, and delivered a validated advanced question. The trace reported `criterion_already_attained`, so prediction was not used. The learner had previously attained the criterion; this was not inferred from the assisted response.

Earlier integration checks also demonstrated evidence synchronization after a Learner Intelligence outage, replay idempotency, and exclusion of assisted observations from eligible independent practice opportunities.

**Evidence:** [Live tutoring evaluation record](results/tutoring-final.json) and observed browser decision trace. The latest interaction results above are Assessment-side submission records, not a separate measurement of downstream progress changes.

## 7. Reliability, limitations and responsible AI

At the implementation checkpoint, the Assessment and Learning Orchestration regression suites reported 341 and 6 passing tests respectively. The frontend build and browser checks also passed. These are implementation stability checks and are not additional measures of AI effectiveness.

Key safeguards and limitations:

- Mathematical validation and evidence admission are deterministic; invalid generation output is rejected rather than delivered.
- Source reference consistency establishes traceability to approved curriculum material, not comprehensive semantic or pedagogical correctness.
- Difficulty classifications are pedagogical MVP rules, not empirically calibrated item response theory estimates.
- The predictive model is based on historical mathematics activity. First-response independence is approximated in the source data, examples within learner histories are correlated, and deployment distribution shift remains unmeasured.
- Assistance classifications and criterion rules prevent assisted success from being treated as independent mastery. Direct objective inference requires approved direct alignment.
- The agent operates within bounded actions and cannot overwrite grades, authorization or progress. Invalid input, stale evidence and provider failures trigger policy-controlled behavior.
- Evaluation uses historical data and pseudonymous demonstration learners. It does not measure outcomes with real middle-school learners, fairness across demographic groups, long-term retention or the comparative effectiveness of tutoring strategies.
- Incomplete generation coverage and local memory limitations remain explicit risks. A pilot would require broader quality evaluation, educator review, privacy review and operational monitoring before real learner use.

## 8. Reproduction and evidence inventory

Preserve the original JSON outputs, including failed cases, rather than rerunning until all cases pass. The assessment reports contain the implementation commit, curriculum revision, case requests, job diagnostics, admitted items and checks. The orchestration report records the scenario outcomes and policy checks. The tutoring record supports the manual live scenario.

From the repository root, use the documented local Docker and Ollama setup with the two published curriculum revisions. Use the evaluated implementation checkpoint to reproduce the code state and configure the model under evaluation explicitly. Follow the evaluation scripts' command-line usage; record new results separately from the frozen outputs. No credentials or real learner identifiers should be committed.

| Evaluation | Reproduction entry point / retained evidence |
|---|---|
| Predictive ML | `ml/learning_pace/`; `docs/evaluation/learning-pace-model.md`; versioned model release |
| Numeric generation | `scripts/evaluation/evaluate_question_generation.py`; three generation reports in `docs/evaluation/results/` |
| Agentic decisions | `scripts/evaluation/evaluate_orchestration.py`; `docs/evaluation/results/orchestration-final.json` |
| Conversational tutoring | Live learner practice through the frontend; `docs/evaluation/results/tutoring-final.json` |
| Curriculum publication and mapping | `docs/evaluation/curriculum-publication.md`, `curriculum-generation-v4.md`, `skill-mapping-generation.md`, `prerequisite-generation.md` |
| Evidence integration | `docs/evaluation/learner-intelligence-integration.md` and service regression tests |

## 9. Capstone synthesis

The integrated system applies methods and lessons from earlier Applied ML, Generative AI Applications and Agentic Workflows projects. The predictive model provides validated probabilistic estimates rather than hard-coded learner profiles; grounded generation produces new structured learning content; and bounded orchestration uses predictions and verified observations to select subsequent activities.

The evidence supports a functioning, integrated AI MVP. The strongest results are deterministic verification, reproducible predictive evaluation, complete standard-difficulty generation coverage with the selected model, and successful bounded orchestration across the evaluated scenarios. The main remaining limitations are generation reliability outside standard difficulty and the absence of empirical evidence of improved learning outcomes. These limitations should be retained in the capstone synthesis and mentor defense rather than obscured through additional unplanned feature development.
