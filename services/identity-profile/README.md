# Identity and Profile Service

## Overview

The Identity and Profile Service manages application identities, pseudonymous learner profiles, account-to-learner relationships, learning contexts and learning preferences for Learning Intelligence.

The service is independently deployable and owns its domain data.

## Technology Stack

- Python 3.14
- FastAPI
- Uvicorn
- Pydantic
- PostgreSQL
- SQLAlchemy
- Psycopg
- Keycloak
- OpenID Connect
- PyJWT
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
(
    set -a
    source ../../.env
    set +a

    python -m uvicorn app.main:create_app --factory --reload
)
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

1. Create `.env` using `.env.example` as a reference and configure database and Keycloak credentials.
2. Start PostgreSQL using `docker compose up -d --wait identity-profile-db`.
3. Provision database roles using `infrastructure/postgres/provision_roles.sql` under the service directory, supplying the schema owner and application passwords through environment variables.
4. Initialize the database schema using the procedure described below.
5. Start the application and supporting services using `docker compose up -d --build --wait`.

The service is accessible at http://127.0.0.1:8001.

API documentation: http://127.0.0.1:8001/docs

Keycloak Administration Console: http://localhost:8080/admin/

## Database Access

The service owns the `identity_profile` PostgreSQL database and schema.

| Role | Responsibility |
|---|---|
| `identity_profile_admin` | Database administration and provisioning |
| `identity_profile_owner` | Schema ownership and initialization |
| `identity_profile_app` | Runtime data access and manipulation |

Database credentials are supplied through environment variables and excluded from source control.

The application role does not have permission to create, alter or drop database tables.

### Database Configuration

| Variable | Purpose |
|---|---|
| `IDENTITY_PROFILE_DB_HOST` | PostgreSQL hostname |
| `IDENTITY_PROFILE_DB_PORT` | PostgreSQL port |
| `IDENTITY_PROFILE_DB_NAME` | Database name |
| `IDENTITY_PROFILE_DB_PASSWORD` | Administrative database password |
| `IDENTITY_PROFILE_DB_OWNER_PASSWORD` | Schema owner password |
| `IDENTITY_PROFILE_DB_APP_PASSWORD` | Application database password |

### Database Schema Initialization

SQLAlchemy models define the database schema.

After PostgreSQL has started and database roles have been provisioned, initialize the schema from the service directory:

```bash
(
    set -a
    source ../../.env
    set +a

    python -m app.database.initialize
)
```

Schema initialization creates missing tables and associated constraints using SQLAlchemy metadata.

The initialization operation is repeatable and does not delete existing tables or records.

During V1 development, database schema versioning is deferred to simplify development and prioritize application functionality.

Changes to existing table structures require explicit schema adjustments or a controlled development database reset. Schema versioning will be introduced once the V1 data model is stabilized.

### Domain Entities

| Entity | Responsibility | Status |
|---|---|---|
| Account | Internal reference to an authenticated identity | Implemented |
| Learner | Pseudonymous learner identity | Model implemented |
| Learner Access | Authorized account-to-learner relationship | Model implemented |
| Learning Context | Provider-specific educational environment | Pending |
| Learning Preferences | Learner, context and curriculum preferences | Pending |

## Authentication

The Identity and Profile Service uses Keycloak as its identity provider and OpenID Connect for authentication.

- Realm: `learning-intelligence`
- Frontend client: `learning-intelligence-web`
- API audience: `identity-profile-api`
- Authentication flow: Authorization Code with PKCE (S256)
- Access token signing algorithm: RS256

Access tokens are validated for cryptographic signature, issuer, audience, expiration, subject and token type.

Signing keys are retrieved through the Keycloak JWKS endpoint and cached.

Authentication credentials are managed exclusively by Keycloak. The service does not store user passwords.

Parent and student roles are represented through authorized account-to-learner relationships rather than global authentication roles.

### Environment Configuration

| Variable | Purpose |
|---|---|
| `IDENTITY_PROFILE_AUTH_ISSUER` | Trusted token issuer |
| `IDENTITY_PROFILE_AUTH_AUDIENCE` | Expected API audience |
| `IDENTITY_PROFILE_AUTH_JWKS_URL` | Public signing key endpoint |

### Realm Provisioning

The sanitized realm configuration is maintained in the repository at:

`infrastructure/keycloak/learning-intelligence-realm.json`

The realm is automatically imported when initializing a new Keycloak environment.

User records and private cryptographic keys are excluded from the committed configuration.

## REST API

### Health Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/live` | Verify service availability |
| GET | `/health/ready` | Verify database connectivity |

Health endpoints do not require authentication.

### Identity Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/identity/me` | Retrieve the authenticated identity |

The endpoint returns the authenticated account subject and issuer.

### Account Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/accounts/me` | Initialize or retrieve the current account |
| GET | `/api/v1/accounts/me` | Retrieve the current account |

Account initialization is explicit and idempotent.

Repeated initialization requests for the same authenticated identity return the existing account without creating duplicate records.

The combination of identity provider issuer and subject uniquely identifies an external authenticated identity.

The internal account identifier remains independent of the identity provider.

### API Response Behavior

| HTTP Status | Meaning |
|---|---|
| 200 | Successful operation |
| 401 | Missing or invalid access token |
| 403 | Account is suspended or deactivated |
| 404 | Requested account has not been initialized |

## Verification

The current automated test suite contains:

| Test Area | Tests |
|---|---:|
| Service liveness | 3 |
| Database readiness | 2 |
| Authentication | 9 |
| Account APIs | 9 |
| Total | 23 |

Functional verification includes:

- PostgreSQL connectivity and role-based database permissions.
- Docker Compose integration.
- Live Keycloak authentication.
- Access token validation in local and container environments.
- Isolated realm import and cryptographic key generation.
- Account initialization and retrieval.
- Account initialization idempotency.
- Account persistence in PostgreSQL.

## Implementation Status

| Capability | Status |
|---|---|
| FastAPI service foundation | Complete |
| PostgreSQL and SQLAlchemy integration | Complete |
| Database role provisioning | Complete |
| Liveness and readiness monitoring | Complete |
| Docker Compose integration | Complete |
| Keycloak and OIDC authentication | Complete |
| Account persistence and APIs | Complete |
| Learner and Learner Access models | Implemented |
| Learner and Learner Access APIs | Pending |
| Learning Context | Pending |
| Learning Preferences | Pending |
| Domain authorization | Pending |
| Account deactivation | Pending |
| Event publishing and transactional outbox | Pending |
| Domain integration testing | Pending |

## Limitations

The current implementation targets V1 development and capstone submission readiness.

The following capabilities are deferred:

- Database schema versioning.
- Production Keycloak deployment.
- Production TLS configuration.
- Signing key rotation testing.
- Identity provider outage handling.
- Production infrastructure hardening.
- Advanced account-sharing workflows.

Domain-level authorization is implemented separately from authentication and must be enforced for all learner-specific operations.
