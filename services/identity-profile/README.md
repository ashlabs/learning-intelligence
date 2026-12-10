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

From the repository root:

1. Create `.env` using `.env.example` as a reference and configure database passwords.
    
2. Start PostgreSQL using `docker compose up -d --wait identity-profile-db`.
    
3. Provision database roles using `infrastructure/postgres/provision_roles.sql` under the service directory, supplying the migration and application passwords through environment variables.
    
4. Start the application using `docker compose up -d --build --wait`.
    

The service is accessible at [http://127.0.0.1:8001](http://127.0.0.1:8001).

## Database Access

The service owns the `identity_profile` PostgreSQL database and schema.

- Administrative role: database administration and provisioning.
    
- Migration role: database schema evolution through Alembic.
    
- Application role: runtime data access.
    

Database credentials are supplied through environment variables and excluded from source control.

## Implementation Status

- FastAPI service foundation: complete.
    
- PostgreSQL and SQLAlchemy integration: complete.
    
- Database role provisioning and access control: verified.
    
- Liveness and database readiness monitoring: verified.
    
- Alembic migration infrastructure: configured.
    
- Docker Compose integration: verified.
    
- Authentication, domain entities, authorization and event publishing: pending.
    

The first domain-specific migration will establish the application tables and protect migration metadata.