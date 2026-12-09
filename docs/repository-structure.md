# Repository Structure

The project follows a monorepo strategy with independently deployable services.

| Directory                         | Responsibility                             |
| --------------------------------- | ------------------------------------------ |
| frontend/                         | User-facing application                    |
| services/identity-profile/        | Learner profiles and preferences           |
| services/curriculum-intelligence/ | Curriculum and skill mapping               |
| services/knowledge-intelligence/  | Knowledge ingestion and retrieval          |
| services/learner-intelligence/    | Learner evidence and analytics             |
| services/predictive-intelligence/ | Predictive model inference                 |
| services/generative-learning/     | Personalized learning content              |
| services/assessment/              | Independent verification and grading       |
| services/learning-orchestration/  | Learning plans and workflows               |
| training/                         | Offline model training pipelines           |
| contracts/                        | Versioned service interface specifications |
| tests/                            | Cross-service integration tests            |
| docs/                             | Technical documentation                    |

## Architectural Principles

- Independently deployable services.
- Explicit service contracts.
- Domain-owned data.
- Independent model training and inference.
- Docker Compose for initial deployment.
