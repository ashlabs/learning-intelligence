# Repository Structure

Learning Intelligence uses a monorepo containing independently deployable services and offline model training. Docker Compose coordinates the local deployment.

## Implemented components

| Location | Responsibility |
|---|---|
| `frontend/` | React and TypeScript learner experience, practice, progress, history, question authoring interfaces and API clients |
| `services/identity-profile/` | Account identities, pseudonymous learners, access relationships, contexts and lifecycle events |
| `services/curriculum-intelligence/` | Source ingestion, structure generation, prerequisite review, canonical skill catalog and curriculum publication |
| `services/learner-intelligence/` | Verified interactions, canonical evidence, deterministic progress, criterion attainment, prediction integration and lifecycle processing |
| `services/predictive-intelligence/` | Independent inference using the evaluated versioned learning-pace model |
| `services/assessment/` | Verified question generation and authoring, mathematical grading, presentations, attempts, conversational tutoring, evidence submission, lifecycle workers |
| `services/learning-orchestration/` | Bounded adaptive decisions, action execution, on-demand generation and approved study-resource discovery |
| `ml/learning_pace/` | Offline history reconstruction, prediction examples, learner-level partitioning, candidate training, diagnostics, held-out evaluation and release packaging |
| `ml/learning_pace/releases/1.0.0/` | Released predictive model and manifest with provenance and evaluation metadata |
| `infrastructure/keycloak/` | Sanitized realm configuration, audiences and service-account roles |
| `scripts/evaluation/` | Integrated numeric generation and agentic decision evaluation scripts |
| `docs/evaluation/` | Historical and final technical evaluation reports and recorded results |
| `compose.yaml` | Local runtime services, workers, databases, networking and persistent volumes |
| `.env.example` | Required environment configuration template; no usable secrets |

There is no separate generative-learning or knowledge-intelligence runtime service in the MVP. Relevant generation capabilities belong to Curriculum Intelligence and Assessment; approved study-resource discovery belongs to Learning Orchestration. Offline training lives under `ml/`, not a runtime service.

## Service conventions

- Python applications are organized under each service's `app/` directory, with tests under `tests/`.
- Each Python service has its own pinned runtime and development dependencies where applicable.
- Database-backed services own their schemas, PostgreSQL roles and initialization procedures; their provision scripts belong to their respective service directories.
- Runtime inference uses an evaluated release artifact, rather than training at service startup.
- Authorization and service boundaries are enforced server-side. Generation and learning decisions are constrained by deterministic policies.
- Evaluation artifacts identify the implementation and data scope used by their respective experiments; older milestone notes describe their historical state, not the current complete implementation.

## Documentation

Use the [root README](../README.md) as the current system overview and the [local setup guide](local-setup.md) as the authoritative cross-service installation and reproduction procedure. Service-level READMEs include earlier development details and may describe historical milestone status.

The [integrated AI evaluation](evaluation/integrated-ai-evaluation.md) consolidates final model comparisons, orchestration scenarios, tutoring evidence and known limitations.
