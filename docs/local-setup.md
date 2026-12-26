# Local Setup and Reproduction

This guide documents the evaluated local capstone environment and a clean-checkout bootstrap workflow. The individual provisioning and initialization procedures were used during development; this consolidated clean-checkout sequence should be validated on a fresh environment before it is treated as a one-command installer. It does not restore the original evaluation database or reproduce its identifiers automatically.

If the application is already configured, skip the first-time steps and use Section 5. Do not delete volumes or reinitialize existing passwords just to run the application.

## 1. Prerequisites

- Git and Docker Desktop with Compose and BuildKit support.
- Ollama running on the host. The evaluated machine was an Apple Silicon MacBook Pro with 24 GB unified memory. Docker services access the host through `host.docker.internal:11434`.
- Python 3.14 for offline ML, local development and host-side evaluation scripts; Node.js 24.15.0 for optional frontend development. Docker builds use their pinned dependencies.
- Internet access to obtain the required Docker images and model artifacts and, optionally, to discover approved study-resource links.

Clone the repository and work from its root:

```bash
git clone https://github.com/ashlabs/learning-intelligence.git
cd learning-intelligence
docker compose version
ollama list
```

Use the evaluated local Ollama model tags `gemma4:12b-mlx` and `qwen3.5:9b`. If they are not installed, obtain the corresponding models through Ollama and confirm their exact tags. The MLX model is platform-dependent; a different model or backend is a new evaluation configuration. Do not substitute the failed 27B trial as the default. Allow sufficient host memory; loading several models at once may exceed available memory.

Verify the committed predictive release files:

```bash
ls -lh ml/learning_pace/releases/1.0.0/
shasum -a 256 ml/learning_pace/releases/1.0.0/model.joblib
```

Expected model SHA-256:

```text
690cb642d8c42ea1dde550c72e80730cd5b28fe04395733521d13a56406b1e47
```

The manifest records the version, feature schema, checksums, dependency versions and held-out evaluation. No training is needed for runtime use.

## 2. Configure credentials and models

Create a local environment file only if it does not already exist:

```bash
test -f .env || cp .env.example .env
chmod 600 .env
```

Edit `.env`. Supply strong, distinct local passwords for the administrative, owner and application roles of each database; Keycloak admin; and RabbitMQ. For local shell compatibility, a random hexadecimal value from `openssl rand -hex 24` is suitable. Do not overwrite credentials for existing database volumes. Keep the two service-client secret fields empty until the realm has been imported.

The evaluated model settings are:

```dotenv
CURRICULUM_GENERATION_MODEL=gemma4:12b-mlx
ASSESSMENT_GENERATION_MODEL=qwen3.5:9b
ORCHESTRATION_MODEL=gemma4:12b-mlx
```

Keep the remaining provider and generation settings from `.env.example`. Never commit `.env`, access tokens, real learner data or unsanitized realm exports.

## 3. First-time database and identity initialization

### 3.1 Start infrastructure

```bash
docker compose up -d --wait identity-profile-db curriculum-intelligence-db learner-intelligence-db assessment-db rabbitmq keycloak
```

Wait until Keycloak is accessible at http://localhost:8080/admin/. Sign in as the configured admin. For a fresh Keycloak instance, create/import the `learning-intelligence` realm from:

```text
infrastructure/keycloak/learning-intelligence-realm.json
```

The current Compose configuration starts Keycloak in development mode and does not automatically mount and import this file. Use the administration console's realm creation/import workflow. Do not import over an already configured realm.

Under Clients, confirm the two confidential service-account clients `assessment-service` and `learner-intelligence-service` are enabled, with the imported roles and audience mappings. Obtain their generated client secrets from the corresponding Credentials pages and set these variables in the local `.env` file:

| Local variable | Keycloak client |
|---|---|
| `ASSESSMENT_EVIDENCE_CLIENT_SECRET` | `assessment-service` |
| `PREDICTIVE_INTELLIGENCE_SERVICE_CLIENT_SECRET` | `learner-intelligence-service` |

Create a synthetic demonstration user in the learning-intelligence realm and set a local password. Do not use a real student's identity. The frontend public client is `learning-intelligence-web` using authorization code flow with PKCE.

### 3.2 Provision the service database roles

On a fresh deployment, run the following from the repository root. This is a Bash block, including on macOS where the default interactive shell may be Zsh. Credentials are taken from the local environment and are not printed.

```bash
bash <<'BASH'
set -e
set -a
source .env
set +a

for service in identity-profile curriculum-intelligence learner-intelligence assessment; do
    db="$(printf '%s' "$service" | tr '-' '_')"
    prefix="$(printf '%s' "$db" | tr '[:lower:]' '[:upper:]')"
    owner_var="${prefix}_DB_OWNER_PASSWORD"
    app_var="${prefix}_DB_APP_PASSWORD"

    if [[ -z "${!owner_var}" || -z "${!app_var}" ]]; then
        echo "Missing database credentials for $service" >&2
        exit 1
    fi

    docker compose exec -T \
        -e "$owner_var=${!owner_var}" \
        -e "$app_var=${!app_var}" \
        "$service-db" sh -c \
        'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' \
        < "services/$service/infrastructure/postgres/provision_roles.sql"
done
BASH
```

The scripts create the service owner and runtime application roles, grant only required database/schema permissions, and define default privileges for new tables. Do not run this block against an existing installation unless intentionally reprovisioning with the same configured credentials.

### 3.3 Build and initialize schemas

```bash
docker compose build
```

Then initialize each service's tables using the schema owner, not the runtime application role:

```bash
bash <<'BASH'
set -e
set -a
source .env
set +a

for service in identity-profile curriculum-intelligence learner-intelligence assessment; do
    prefix="$(printf '%s' "$service" | tr '-' '_' | tr '[:lower:]' '[:upper:]')"
    owner_var="${prefix}_DB_OWNER_PASSWORD"

    docker compose run --rm --no-deps -T \
        -e "$owner_var=${!owner_var}" \
        "$service" python -m app.database.initialize
done
BASH
```

The initializers create missing tables. They do not delete existing rows and are not a schema migration system. Back up data and apply explicit schema changes when evolving an existing deployment.

### 3.4 Seed the canonical skill catalog

The seed script is a repository file outside the Docker image's copied `app/` directory. Execute it via standard input inside the Curriculum Intelligence image, where its runtime dependencies and database settings are already configured:

```bash
docker compose run --rm --no-deps -T curriculum-intelligence python - \
  < services/curriculum-intelligence/scripts/seed_canonical_skills.py
```

A new catalog should report eight inserted skills; re-running against an unchanged catalog reports eight unchanged skills. Conflicting definitions are rejected, not silently overwritten.

### 3.5 Start the complete application

```bash
docker compose up -d --build --wait
docker compose ps
```

Enter the demo application at http://127.0.0.1:3000. If sign-in is unsuccessful, verify Keycloak's realm, public client, redirect URI and configured issuer. Use the documented loopback hosts; changing the origin requires corresponding authentication configuration.

## 4. Create a demonstration learning environment

A clean checkout has no learner, published curriculum or practice history. The original Grade 7 revision 15 and Bennett revision 18 were created through authenticated ingestion, review and publication; their original database is not bundled. To build a fresh demonstration, use the committed minimal Grade 7 syllabus:

```text
services/curriculum-intelligence/reports/experiments/exp-ci-03/syllabus.txt
```

This sample is suitable for testing the ingestion workflow. Fresh model-generated objectives, IDs, revisions and mappings may differ from the recorded evaluation state. Do not label a new run as the original experiment.

### 4.1 Initialize a learner and context

1. Sign in at http://127.0.0.1:3000 with the synthetic Keycloak account. The application initializes the current account when retrieving learner profiles.
2. For API setup, use http://127.0.0.1:8001/docs and http://127.0.0.1:8002/docs. Authenticate with the signed-in user's valid bearer access token. On the same local browser, open Developer Tools > Network, reload the signed-in frontend, select a request to `/api/identity/v1/accounts/me` and copy its Authorization header. In Swagger's bearer authorization field, enter only the token part. Tokens expire; obtain a fresh token if needed. Never paste tokens in chat or commit them.
3. If needed, call `POST /api/v1/accounts/me` on Identity and Profile. Create a learner using `POST /api/v1/learners`:

```json
{
  "display_name": "Demo Learner",
  "timezone": "America/Los_Angeles",
  "preferred_language": "en",
  "role": "student"
}
```

4. Record the returned `learner_id`. Create the context via `POST /api/v1/learners/{learner_id}/contexts`:

```json
{
  "display_name": "School Mathematics",
  "context_type": "school"
}
```

Record the returned `context_id`.

### 4.2 Ingest and review the curriculum

Use Curriculum Intelligence at http://127.0.0.1:8002/docs. In the following paths, let `C` represent the new `curriculum_id`; all curriculum paths start with `/api/v1/curricula`.

| Operation | Endpoint suffix / payload |
|---|---|
| Create draft | `POST /api/v1/curricula` with `{"title":"Grade 7 Mathematics — Demo","subject":"Mathematics","grade_level":"7","language":"en"}` |
| Upload syllabus | `POST /C/sources` (multipart file and current `expected_revision`) |
| Extract source | `POST /C/sources/{source_id}/extract` with `{"expected_revision":N}`; check `GET /C/sources/{source_id}/jobs` and extracted text |
| Generate structure | `POST /C/generate-structure` with `{"expected_revision":N,"overwrite_existing":false}`; poll `GET /C/generation-status` |
| Review and edit structure | `GET /C/structure`, then `PUT /C/structure` if correction is required |
| Generate prerequisites | `POST /C/generate-prerequisites` with current revision; poll `GET /C/prerequisite-generation-status` |
| Review prerequisites | `GET /C/prerequisites`; save reviewed graph with `PUT /C/prerequisites` |
| Generate canonical mappings | `POST /C/generate-skill-mappings` with current revision; poll `GET /C/skill-mapping-generation-status` |
| Review mappings | `GET /C/skill-mappings`, then `PUT /C/objectives/{objective_id}/skill-mappings` for each objective |

For every revision-controlled operation, replace `N` with the latest actual `draft_revision`; obtain it from `GET /api/v1/curricula/{curriculum_id}`. Wait until asynchronous processing finishes before issuing the next generation request. If a job fails, read its diagnostics and resolve the source/model issue rather than approving invalid output.

Review the generated curriculum for accuracy, complete structure, prerequisites without cycles, and skill alignment. The official eight-skill catalog is available from authenticated `GET /api/v1/canonical-skills`. Approve direct mappings only if the objective genuinely matches the canonical skill; use partial or unsupported resolutions where appropriate. Do not approve every proposal blindly.

For example, to approve a genuinely direct mapping for one objective, use the following request shape (substitute the latest revision and real skill UUID):

```json
{
  "expected_revision": 12,
  "resolution_status": "mapped",
  "resolution_rationale": "The reviewed objective directly covers the canonical skill.",
  "mappings": [
    {
      "skill_id": "REPLACE_WITH_ACTUAL_SKILL_UUID",
      "alignment_type": "direct",
      "rationale": "The objective assesses the same skill.",
      "review_status": "approved"
    }
  ]
}
```

The API requires all objectives to have a recorded mapping resolution and no pending proposals. A reviewed unsupported objective may have an empty mappings list with an explicit rationale. Revision 12 above is an illustration, not the expected revision of a fresh curriculum. Consult the Swagger schemas when editing complete prerequisite or mapping records; response-only metadata is not accepted in update payloads.

### 4.3 Publish and associate

1. `GET /api/v1/curricula/{curriculum_id}/readiness`: confirm `ready: true`.
2. `POST /api/v1/curricula/{curriculum_id}/submit-for-review` with the current `expected_revision`.
3. Retrieve the new revision and `POST /api/v1/curricula/{curriculum_id}/approve` with `{"expected_revision":N,"prerequisites_reviewed":true}` after actual human review.
4. Confirm `GET /api/v1/curricula/{curriculum_id}/published` returns approved content.
5. Associate the curriculum using `POST /api/v1/learners/{learner_id}/contexts/{context_id}/curriculum-associations` on Curriculum Intelligence, with `{"curriculum_id":"REPLACE_WITH_PUBLISHED_CURRICULUM_UUID"}`.

Reload the frontend. Open My Learning, select the published curriculum and start practice on a supported objective. If generation cannot produce a verified item, try another activity, tutor support or a validated instructor question; do not bypass verification.

### 4.4 Representative demonstration

- Show the curriculum hierarchy, supported objectives and learner progress.
- Start adaptive practice. Submit an independent answer; check verified grading and practice history.
- Submit an incorrect valid numeric response and start tutoring. Respond to the guiding questions, then submit the original answer; confirm assisted classification.
- Continue practice and observe difficulty or reassessment selection. Use the evaluation diagnostics for the decision source, prediction availability, and execution status.
- For a supported skill with at least three eligible historical responses and no prior criterion attainment, request a pace estimate; verify that ineligible evidence, unsupported skills, or attained criteria yield the documented abstention behavior.
- Show a resource recommendation from the approved provider when relevant. External discovery requires connectivity; the application also has chapter-level links as fallback.

See the [integrated evaluation](evaluation/integrated-ai-evaluation.md) for the frozen observed outcomes. These scenarios demonstrate system behavior, not real learning efficacy.

## 5. Subsequent runs and health checks

For an existing configured deployment, do not repeat Section 3:

```bash
docker compose up -d --build --wait
docker compose ps
```

Check runtime readiness:

```bash
for port in 8001 8002 8003 8004 8005 8006; do
  printf '\nPort %s: ' "$port"
  curl -fsS "http://127.0.0.1:$port/health/ready" || break
done
printf '\nFrontend: '
curl -fsS http://127.0.0.1:3000/healthz
```

Check model selection without exposing secrets:

```bash
docker compose exec -T assessment printenv ASSESSMENT_GENERATION_MODEL
docker compose exec -T assessment-generation-worker printenv ASSESSMENT_GENERATION_MODEL
docker compose exec -T learning-orchestration printenv ORCHESTRATION_MODEL
```

Expected: Qwen 9B for the first two, Gemma 4 12B MLX for orchestration.

Stop the application without removing data:

```bash
docker compose down
```

Avoid `docker compose down -v` unless deliberately destroying all local application data.

## 6. Dependency reproducibility and development checks

Runtime builds use each service's `requirements.lock`. Development environments use the corresponding `requirements-dev.lock`. Do not combine multiple services in one environment because each uses an independent `app` package. The root `requirements.txt` is the offline ML environment snapshot for the capstone submission; `ml/learning_pace/requirements.lock` is its pinned training specification.

For optional local service development, for example Assessment:

```bash
cd services/assessment
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.lock
python -m pytest -q
python -m ruff check .
deactivate
cd ../..
```

Database integration tests require separately provisioned test databases and appropriate test settings; refer to the relevant service tests and `provision_test_database.sql` where present. Never point destructive integration-test setup at a learner demonstration database. Use the explicit integration-test flags only with the separate test database.

The frontend can be linted and built independently:

```bash
cd frontend
npm ci
npm run lint
npm run build
cd ..
```

The baseline test results are recorded in the evaluation reports; they are not a claim that every test was rerun after documentation changes.

## 7. Reproduce predictive ML evaluation

Obtain the corrected collapsed ASSISTments 2009–2010 Skill Builder CSV from the [official dataset page](https://sites.google.com/site/assistmentsdata/home/2009-2010-assistment-data/skill-builder-data-2009-2010). Place it under the ignored local path `data/raw/skill_builder_data_corrected_collapsed.csv`. Verify the input SHA-256 matches the manifest:

```bash
shasum -a 256 data/raw/skill_builder_data_corrected_collapsed.csv
```

Expected:

```text
162ef8d2d28bcbfea6591a282994062bd8d5eaa00636544292a0d268dca6e5da
```

From the repository root, use a separate Python 3.14 virtual environment for offline ML. The following example writes all reproduction outputs to an ignored directory and does not modify the release:

```bash
test -x ml/learning_pace/.venv/bin/python || python3.14 -m venv ml/learning_pace/.venv
source ml/learning_pace/.venv/bin/activate
python -m pip install -r ml/learning_pace/requirements.lock
python -m pip check

mkdir -p data/processed/learning-pace-reproduction
OUT=data/processed/learning-pace-reproduction

python ml/learning_pace/prepare_histories.py \
  data/raw/skill_builder_data_corrected_collapsed.csv --output "$OUT/histories.csv"

python ml/learning_pace/build_examples.py "$OUT/histories.csv" \
  --output "$OUT/examples.csv"

python ml/learning_pace/split_examples.py "$OUT/examples.csv" \
  --output "$OUT/partitioned.csv"

python ml/learning_pace/train_candidates.py "$OUT/partitioned.csv" \
  --output "$OUT/validation_metrics.csv"

python ml/learning_pace/diagnostics.py "$OUT/partitioned.csv" \
  --output-dir "$OUT/validation"

python ml/learning_pace/evaluate_test.py "$OUT/partitioned.csv" \
  --output-dir "$OUT/test"
deactivate
```

The fixed partitioned dataset checksum and model release checksum are enforced by the evaluation and packaging scripts. The held-out evaluation writes CSV results, the candidate model and the release gate JSON. Compare new outputs against the manifest and [model evaluation](evaluation/learning-pace-model.md). If packaging is needed, run `package_release.py --data-dir "$OUT/test" --release-dir "$OUT/release"` using the same ML environment; the destination must not already exist. Do not overwrite `ml/learning_pace/releases/1.0.0/`.

## 8. Reproduce generative and agentic evaluation

The original numeric evaluation used Grade 7 Mathematics revision 15, one job per skill/difficulty cell, no manual retries and the bounded generation policy. The original reports are under `docs/evaluation/results/`. Preserve them, including the failed 27B run.

For a repeat on the original local database and implementation, from the repository root with the Assessment virtual environment activated:

```bash
python scripts/evaluation/evaluate_question_generation.py \
  --output /tmp/assessment-generation-reproduction.json
```

Before running this script, copy the authorized owner's local browser Authorization header to the macOS clipboard; the script reads it using `pbpaste` and does not write credentials into the report. The original script deliberately binds to the evaluated curriculum UUID and revision. On a fresh database, use a temporary copy of the script with the two constants `CURRICULUM_ID` and `REVISION` set to the new approved curriculum's actual values, and record that change as a different run. The matrix requires a direct approved mapping for each of the eight skills. A fresh curriculum with different coverage cannot reproduce that matrix unchanged. Use a new output path; do not overwrite a published evaluation.

The agentic decision evaluation exercises fixed synthetic observations with the actual deployed orchestration model, with one injected provider failure and no database writes:

```bash
docker compose exec -T \
  -e EVALUATION_COMMIT="$(git rev-parse HEAD)" \
  learning-orchestration python - \
  < scripts/evaluation/evaluate_orchestration.py \
  > /tmp/orchestration-reproduction.json
```

Review the observed scenario outputs. LLM behavior, processing times, inventory duplicate detection and seeds may differ between runs. Passing policy checks does not establish optimal pedagogical decisions.

For conversational tutoring and evidence integration, repeat the live scenario in Section 4.4 using a synthetic learner. The recorded dialogue and assistance evidence are in `docs/evaluation/results/tutoring-final.json`.

For the original experiments and conclusions, refer to [Integrated AI evaluation](evaluation/integrated-ai-evaluation.md) and the versioned artifacts. The original generation and orchestration JSON reports identify the evaluated implementation checkpoint. Keep original evidence distinct from incremental product improvements.
