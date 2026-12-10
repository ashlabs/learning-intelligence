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

## Authentication

The Identity and Profile Service uses Keycloak as its identity provider and OpenID Connect for authentication.

- Realm: `learning-intelligence`
- Frontend client: `learning-intelligence-web`
- API audience: `identity-profile-api`
- Authentication flow: Authorization Code with PKCE (S256)
- Access token signing algorithm: RS256

Access tokens are validated for cryptographic signature, issuer, audience, expiration, subject and token type. Signing keys are retrieved through the Keycloak JWKS endpoint and cached.

### Authenticated endpoint

`GET /api/v1/identity/me`

Returns the authenticated account subject and issuer. Missing or invalid access tokens return HTTP 401.

### Environment configuration

|Variable|Purpose|
|---|---|
|`IDENTITY_PROFILE_AUTH_ISSUER`|Trusted token issuer|
|`IDENTITY_PROFILE_AUTH_AUDIENCE`|Expected API audience|
|`IDENTITY_PROFILE_AUTH_JWKS_URL`|Public signing key endpoint|

### Realm provisioning

The sanitized realm configuration is maintained in `infrastructure/keycloak/learning-intelligence-realm.json` and automatically imported during initial Keycloak startup.

User records and private cryptographic keys are excluded from the committed configuration.

### Verification

- Nine automated authentication tests.
- Five existing service regression tests.
- Successful live authentication in local and Docker environments.
- Successful isolated realm import and signing key generation.

### Limitations

Keycloak runs in development mode. Production deployment, TLS configuration, signing key rotation testing and identity provider outage handling are deferred. Domain-level authorization is implemented separately from authentication.