# Identity and Profile Service

## Overview

The Identity and Profile Service manages application identities, learner profiles, profile relationships and learning preferences for Learning Intelligence.

The service is independently deployable and owns its domain data.

## Technology Stack

- Python 3.14
- FastAPI
- Uvicorn
- Pydantic
- pytest
- Ruff
- Docker

## Local Development

Run the following commands from the service directory:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.lock
python -m pip install --no-deps -e .
```

Start the service:

```bash
python -m uvicorn app.main:create_app --factory --reload
```

API documentation: http://127.0.0.1:8000/docs

## Quality Checks

```bash
python -m pytest -v
python -m ruff check .
python -m ruff format --check .
python -m pip check
```

## Docker Deployment

```bash
docker build -t learning-intelligence/identity-profile:0.1.0 . \
    && docker run -d \
        --name identity-profile \
        -p 127.0.0.1:8001:8000 \
        learning-intelligence/identity-profile:0.1.0
```

## Health Monitoring

| Endpoint | Responsibility |
|---|---|
| GET /health/live | Application process liveness |

Readiness monitoring will be introduced with infrastructure dependencies.

## Implementation Standards

- Application factory pattern.
- Modular API routers.
- Typed response schemas.
- Independent dependency management.
- Version-pinned production and development dependencies.
- Digest-pinned container base image.
- Non-root container execution.
- Automated testing and code quality verification.

## Implementation Status

The service foundation is implemented and verified. Persistence, authentication, authorization, domain APIs and event publishing are pending implementation.