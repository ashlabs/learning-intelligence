# Learning Intelligence

Learning Intelligence is a Master's in AI capstone prototype that transforms user-provided curricula into personalized, adaptive learning experiences. It integrates predictive machine learning, grounded generative AI, and bounded agentic learning orchestration.

## Problem and scope

Learners follow curricula at different paces, but conventional practice often provides fixed questions and limited feedback about what to study next. This system connects curriculum objectives, verified assessment evidence, and estimates of near-term criterion attainment to select subsequent learning activities.

The MVP targets middle-school mathematics. It was evaluated with two published curricula and eight canonical skills. This is a local, demonstrable prototype; it is not a validated educational intervention, a school-ready product, or an automated certification of mastery.

## What the application supports

- Ingest curriculum documents, generate a proposed structure, prerequisites, and skill mappings, and publish the curriculum after human review.
- Associate published curricula with pseudonymous learner profiles and learning contexts.
- Deliver verified instructor-authored and AI-generated practice questions at foundational, standard, and advanced difficulty.
- Grade mathematical answers independently of the LLM, record independent and assisted responses separately, and maintain deterministic learner progress.
- Estimate the probability of first criterion attainment within three and five eligible practice opportunities when sufficient evidence exists.
- Provide conversational tutoring, intermediate reasoning checks, progressive hints, worked explanations, and study-resource recommendations from an approved provider.
- Recommend subsequent practice, difficulty adjustments, reassessment, or tutoring within bounded policies. Request new verified items when appropriate and fail safely when generation is unavailable.
- Browse curricula, practice, track progress, and revisit prior practice through a responsive learner-facing application.

The evaluated MVP used authenticated APIs for curriculum publication and setup, with a learner-focused frontend. The school-demo refinement adds role-specific school management, curriculum authoring and assignment, learner diagnostics and progress, educator and parent views, and demo feedback.

## School demonstration

The UX refinement provides role-specific dashboards, collapsible
curriculum navigation, URL-based workspaces, simplified school
management, and guided curriculum authoring. Persona switching
refreshes the authorized workspace.

See the [School demo runbook](docs/school-demo-readiness.md) and [synthetic Grade 7 syllabus](docs/demo/synthetic-grade-7-mathematics.txt) for preparation, persona walkthroughs and focused validation. Use fictional identities and synthetic data only.

The demonstration refinement is separate from the academic submission baseline (`main`, commit `4357bfc`). The evaluation results below describe the previously evaluated capstone implementation, not a new school trial or proof of educational effectiveness.

## Integrated architecture

```mermaid
flowchart TD
    U["Learner / curriculum owner"] --> WEB["React frontend"]
    WEB <-->|"OpenID Connect"| KC["Keycloak"]
    WEB --> ORCH["Learning Orchestration"]
    WEB --> ID["Identity & Profile"]
    WEB --> CI["Curriculum Intelligence"]
    WEB --> AS["Assessment"]
    WEB --> LI["Learner Intelligence"]
    ORCH --> ID
    ORCH --> CI
    ORCH --> AS
    ORCH --> LI
    ORCH --> LLM["Ollama (local LLMs)"]
    ORCH --> R["Approved study links (OpenStax)"]
    CI --> LLM
    AS --> CI
    AS --> ID
    AS --> LLM
    AS --> V["Deterministic math validation and grading"]
    V --> AS
    AS -->|"Verified evidence"| LI
    LI -->|"Aggregate features"| PI["Predictive Intelligence"]
    PI -->|"3- and 5-opportunity probabilities"| LI
    ML["Offline training and evaluation"] -->|"Versioned model release"| PI
    ID --> DB1[("Identity PostgreSQL")]
    CI --> DB2[("Curriculum PostgreSQL")]
    AS --> DB3[("Assessment PostgreSQL")]
    LI --> DB4[("Learner PostgreSQL")]
    ID -.-> MQ["RabbitMQ / lifecycle events"]
    AS -.-> MQ
    LI -.-> MQ
```

The diagram represents logical responsibilities and principal data flows; asynchronous workers belong to their respective services. Each database-backed service owns its data. The predictive service is independent of training and does not receive learner identifiers.

### Learning loop

1. Resolve the authorized learner, published curriculum revision, objective, and canonical skill.
2. Observe verified evidence, current progress, tutoring status, and valid learning-pace predictions where available.
3. Apply deterministic preconditions and construct permitted learning actions; the agent selects an action from this set or uses a deterministic fallback.
4. Present a verified question, request bounded on-demand generation, or deliver tutoring or study-resource support.
5. Independently grade the response, record assistance and submit eligible evidence; Learner Intelligence updates progress.
6. Reassess the learner's state and select the next activity.

Deterministic services retain authority over authorization, item admission, grading, evidence and criterion attainment. The LLM cannot override those decisions. Direct mastery inference requires an approved direct curriculum mapping; partial mappings contribute separately identified canonical skill evidence.

## Prior capstones integrated

| Prior project                                                                                         | Contribution to Learning Intelligence                                                                                                                                                                     |
| ----------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Applied ML — [Bank Marketing](https://github.com/ashlabs/bank-marketing-subscription-prediction)      | Data preparation, leakage-resistant evaluation, statistical baselines, probabilistic model selection and interpretation. Applied to learning-pace prediction rather than reusing a domain-specific model. |
| Generative AI Applications — [AI Handwriting Studio](https://github.com/ashlabs/handwriting-studio)   | Constrained generation, structured outputs, evaluation of generated artifacts and explicit failure handling. Applied to source-grounded curriculum and assessment generation.                             |
| Agentic Workflows — [Job Application Assistant](https://github.com/ashlabs/job-application-assistant) | Stateful workflow decisions, bounded action selection, validation of model outputs and deterministic safeguards. Applied to adaptive learning and conversational tutoring.                                |

The components form one feedback loop: grounded assessment supplies verified learner evidence; the predictive model interprets eligible evidence; orchestration uses those observations to select subsequent learning activity.

## Stack and evaluated models

Python 3.14, FastAPI, SQLAlchemy, PostgreSQL, Keycloak, RabbitMQ, React, TypeScript, Vite, Nginx, Docker Compose and Ollama.

| Capability | Evaluated configuration |
|---|---|
| Curriculum structure, prerequisites and skill mapping | `gemma4:12b-mlx` |
| Assessment question generation and conversational tutoring | `qwen3.5:9b` |
| Bounded learning orchestration | `gemma4:12b-mlx` |
| Learning-pace inference | Gradient boosting, `learning-pace-1.0.0` |

The model release is committed under `ml/learning_pace/releases/1.0.0/`. The underlying historical data is not bundled; it is needed only to reproduce training.

## Run the application

See [Local setup and reproduction](docs/local-setup.md) for first-time installation, credentials, database provisioning, catalog seeding, a demonstration curriculum and evaluation commands. Do not reset existing volumes to run the application.

After initial setup, from the repository root:

```bash
docker compose up -d --build --wait
docker compose ps
```

| Local interface | URL |
|---|---|
| Learning Intelligence frontend | http://127.0.0.1:3000 |
| Keycloak administration | http://localhost:8080/admin/ |
| Identity & Profile API | http://127.0.0.1:8001/docs |
| Curriculum Intelligence API | http://127.0.0.1:8002/docs |
| Learner Intelligence API | http://127.0.0.1:8003/docs |
| Predictive Intelligence API | http://127.0.0.1:8004/docs |
| Assessment API | http://127.0.0.1:8005/docs |
| Learning Orchestration API | http://127.0.0.1:8006/docs |

## Evaluation summary

The integrated evaluation used historical ASSISTments data and synthetic or pseudonymous demonstration learner scenarios.

| Evaluation | Observed result |
|---|---|
| Published curriculum coverage | Grade 7 revision 15: 8 direct mappings; Bennett revision 18: 3 partial mappings and 7 unsupported objectives |
| Predictive learning pace | Held-out Brier scores 0.2000 (3 opportunities) and 0.1774 (5), compared with strong baselines 0.2076 and 0.1865 |
| Numeric generation | Gemma: 10/24 jobs successful; Qwen 9B: 15/24. Qwen covered all 8 standard-difficulty cells. |
| Learning orchestration | 11/11 scenario policy checks passed; 7 real model decisions and 4 deterministic decisions |
| Conversational tutoring | Live corrective dialogue, intermediate verification, assisted answer evidence and subsequent advanced reassessment |
| Reliability | Independent grading, evidence idempotency, outage recovery and authorization validated; 341 Assessment and 6 orchestration regression tests passed at the evaluated implementation checkpoint |

See [Integrated AI evaluation](docs/evaluation/integrated-ai-evaluation.md) for methodology, complete results, raw evaluation artifacts, constraints and limitations. Earlier service-specific evaluations are retained as development evidence.

## Responsible AI and limitations

- Predictions estimate an operational criterion, not comprehensive mastery or calendar time. Predictions are restricted to MATH-001 through MATH-007; MATH-008 supports descriptive progress tracking.
- Historical dataset quality and distribution shift constrain predictive generalization. Live learner outcomes, retention and demographic fairness have not been established.
- Question generation remains imperfect, particularly outside standard difficulty. Invalid candidates are rejected. Source-reference consistency does not guarantee complete semantic or pedagogical correctness.
- Difficulty is defined pedagogically, not calibrated empirically through item response theory.
- Assistance and answer exposure are tracked separately; assisted and otherwise ineligible evidence must not be treated as independent achievement.
- Learning resources are restricted to approved sources. Human review, suitable privacy controls, broader evaluation and monitoring would be needed before use in a school.
- This deployment uses local development infrastructure and synthetic demonstration identities, not production authentication hardening or real student records.

## Repository and reproducibility

- [Repository structure](docs/repository-structure.md)
- [Local setup and reproduction](docs/local-setup.md)
- [Integrated AI evaluation](docs/evaluation/integrated-ai-evaluation.md)
- [Predictive model evaluation](docs/evaluation/learning-pace-model.md)
- [Curriculum publication validation](docs/evaluation/curriculum-publication.md)
- [Learner Intelligence integration](docs/evaluation/learner-intelligence-integration.md)

Python service dependency versions are pinned in their own `requirements.lock` and `requirements-dev.lock` files. Offline ML has its own dependency lock and root `requirements.txt` reproducibility snapshot. Frontend dependencies are pinned by `frontend/package-lock.json`. Docker Compose describes the runtime infrastructure.

**Project status:** Evaluated capstone MVP; ongoing product refinement is separate from the frozen evaluation evidence.
