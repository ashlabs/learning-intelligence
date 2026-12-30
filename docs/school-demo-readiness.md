# Learning Intelligence — school demo runbook

This runbook covers the demonstration refinement, not a new academic evaluation.
The submission-ready baseline is commit `4357bfc` on `main`. Keep this
refinement on `feature/school-demo-readiness` and subsequent UX changes on `feature/school-demo-ux` until separately approved.
Use fictional identities, the synthetic syllabus and locally generated demo
records; never use actual student records or credentials in screenshots or exports.

## 1. Prepare the environment

For an existing configured installation, start Docker Desktop and host Ollama.
From the repository root:

```bash
ollama list
docker compose up -d --build --wait
docker compose ps
```

Open the configured frontend origin (normally http://127.0.0.1:3000).
For a first-time environment, follow [Local setup and reproduction](local-setup.md)
including the realm setup, database roles, table initialization and skill catalog.
For an upgraded demo database, use the documented schema-owner initialization
for missing tables as needed; it is not a general schema migration mechanism.
Do not remove volumes or overwrite existing passwords. The configured local model
tags are listed in the local setup guide. Confirm the workers are running before
attempting AI generation.

## 2. Prepare synthetic accounts and school

Use an existing synthetic demo school if available. Suggested separate Keycloak
users for scope validation:

| Fictional account | Intended use |
|---|---|
| demo-admin | Administer the demo institution |
| demo-teacher | Teach the Grade 7 Mathematics class |
| demo-student | Learn as a fictional student |
| demo-parent | Access only the linked fictional child's progress |
| demo-unlinked | Negative authorization check; no educational relationship |

Create missing users in the `learning-intelligence` realm at
http://localhost:8080/admin/, set local passwords, and sign in to the application
with each account so Identity & Profile can initialize it. Copy the internal
account identifier from **Account details** for the explicit relationship setup.
These labels are examples, not required usernames; never commit passwords.

The existing trusted local bootstrap is only for a new synthetic demonstration
school. Substitute the initialized demo administrator account UUID below.
The seed also grants that account a teacher membership and assigns it to the
created class. Omit learner IDs to start with an empty class.

```bash
docker compose exec -T identity-profile python - --account-id DEMO_ADMIN_UUID \
  --confirm-synthetic-demo < services/identity-profile/scripts/seed_school_demo.py
```

Use `--learner-id SYNTHETIC_LEARNER_UUID` only for a fictional learner already
accessible to that account and not enrolled in another school. The seed is not
a production onboarding or guardian-verification mechanism. Avoid rerunning it
for an already established demo school.

Sign in as the administrator. Select the Administrator persona; use the
existing class or create a class. Grant the separate teacher account school
access and assign it to the class. Enroll or onboard the fictional learner and
link the student account. From student enrollment, use **Manage parent access**
to link the separately initialized fictional parent account. Verify the names
and relationships in the UI; sign out and back in when switching between accounts.

## 3. Prepare the learning content before the live demo

Use a previously reviewed, published *synthetic* mathematics curriculum or
upload [synthetic-grade-7-mathematics.txt](demo/synthetic-grade-7-mathematics.txt)
through Curriculum Management. The fixture has four units and eight topic
objectives designed to correspond to the existing canonical catalog; generated
structure and mapping coverage are not guaranteed.

1. Create the curriculum, upload the text syllabus and wait for extraction.
2. Generate structure, prerequisites and canonical skill mappings. Inspect the
   source-grounded output and review accuracy, completeness and prerequisites.
3. Review mapping recommendations in groups where appropriate; resolve exceptions
   manually. A direct alignment requires genuine objective coverage; partial
   alignment is related evidence and an unsupported objective is not automatically
   assessable. Confirm decisions only after review.
4. Publish the reviewed revision. Assign it to the demo class and set an
   educator-defined unit milestone if desired.

Generate and review content ahead of the live walkthrough. Local AI generation
can take several minutes and can fail validation; do not depend on a live
publication job for the demonstration. Never approve fabricated alignments to
force coverage.

## 4. Demonstration sequence

| Persona | Show | Expected behavior |
|---|---|---|
| Administrator | School, class, staff, student and parent relationships; curriculum assignment | Authorized institutional scope; separate Keycloak authentication and educational access |
| Teacher | Assigned class, curriculum/revision, learner progress and intervention recommendations | Class-scoped evidence and recommendations, not automated risk labels |
| Teacher | Assign a formative skill check | Targets refer to the authorized learner and published curriculum revision |
| Learner | My Learning, assigned curriculum, diagnostic | Verified questions, automatic advance after submission, answer focus; report checked versus unassessed skills |
| Learner | Unit/topic/objective progress, canonical proficiency, practice target and learning plan | Direct and related evidence remain distinct; no inference from missing mappings |
| Learner | Practice, tutoring, study resources and recap | Independently verified grading; assisted work remains separate; unavailable questions fail safely |
| Teacher | Open assigned check results; close the check when appropriate | Qualifying verified independent responses within the assignment window, not a controlled examination |
| Parent | Linked child, shared proficiency, progress and recommendations | Read-only, linked-child scope; no unrelated learner records |
| Any persona | Demo feedback | Optional local JSON export without account or learner identifiers |

Allow time for verified evidence synchronization. A correct diagnostic response
does not establish proficiency. The existing practice goal requires three
consecutive eligible independent correct responses. Prediction outputs estimate
attainment within three and five eligible practice opportunities, not sessions,
calendar time, or guaranteed mastery. For supported predictions, explain the
availability and uncertainty without inventing scores.

If live question generation fails, use the application's safe retry or tutoring
path. Reuse only permitted verified items from the existing service fallback;
never substitute unverified answers or change the grading/evidence guards to
make a demo succeed.

## 5. Focused acceptance checklist

Record actual pass/fail/blocked outcomes locally; this is a checklist, not a
claim that every test has already passed.

- [ ] App and workers start; sign-in and persona navigation work.
- [ ] Administrator creates or selects a class, assigns a teacher, enrolls a
      fictional student, links a parent and assigns the published revision.
- [ ] Curriculum fixture extraction and structure/mapping review are accurate,
      publication succeeds and revision semantics remain intact. If using an
      existing reviewed synthetic curriculum, note that separately.
- [ ] Teacher sees only assigned class scope; student sees own learning context.
- [ ] Learner completes a diagnostic; checked, unassessed, correct and incorrect
      results are distinct; submitted answers advance automatically.
- [ ] Practice, tutoring, progress, recommendations and history work; only
      qualifying independent evidence contributes to the practice goal.
- [ ] Teacher-assigned check results update and can be closed; pending evidence
      and unavailable targets are not silently counted as incorrect.
- [ ] Linked parent sees the intended child; the unlinked account cannot access
      that child's records; revoke a test link and confirm access is denied
      after refresh/re-authentication, without deleting learning history.
- [ ] Scope restrictions hold in service tests; unauthorized requests fail
      even if a client attempts to bypass navigation restrictions.
- [ ] Optional feedback exports contain only the documented fields; do not
      include exports in the repository.
- [ ] No real names, files, learner records, credentials or raw logs are committed.

Optional: follow [Formative comparison and feedback](evaluation/school-demo-feedback.md)
for two closed, non-overlapping checks on the same learner/context/revision.
Only paired checked targets count; this is descriptive and not a causal study.

Run focused local regressions (existing service virtual environments; use the
dependency setup from the local setup guide if missing):

```bash
(cd services/identity-profile && .venv/bin/python -m pytest tests/test_account_personas.py tests/test_school_scope.py -q)
(cd services/curriculum-intelligence && .venv/bin/python -m pytest tests/test_school_context_authorization.py tests/test_skill_mapping_generation.py tests/test_skill_mapping_suggestions.py -q)
(cd services/learner-intelligence && .venv/bin/python -m pytest tests/test_school_progress_api.py -q)
(cd services/assessment && .venv/bin/python -m pytest tests/test_question_generation.py tests/test_assigned_checks.py tests/test_tutoring_guidance.py -q)
(cd frontend && node --test tests/*.test.mjs && npm run build)
git diff --check
```

Do not interpret skipped PostgreSQL integration tests as passes, or run
destructive test setup against the demo databases. See the separate database
instructions in the local setup guide for optional integration testing.

## 6. Submission boundary

Before submission, keep `main` at the evaluated baseline; review and commit
demonstration changes only on the feature branch. The original evaluated metrics,
Reflective Synthesis Paper and presentation are not updated by this runbook.
Exclude untracked submission documents, real source syllabi, workspace files,
secrets and personal exports from the feature commit.

This prototype is suitable for a synthetic local demonstration, not a production
school deployment. Full institutional privacy and safeguarding review, guardian
verification, operational hardening, larger catalogs, empirical assessment
calibration and formal evaluation of educational effectiveness remain future work.

## 7. UX refinement and local validation

The UX refinement introduces:

- A consistent white-first interface and role-specific workspaces.
- Collapsible curriculum trees with progress and milestone indicators.
- Learner, teacher, parent and administrator dashboards.
- URL-based navigation and authorized persona switching.
- A guided curriculum authoring and publication workflow.
- Automatic extraction after document upload and grouped mapping review.

Local validation confirmed successful navigation and the reviewed
workflows across all four personas. Persona switching reloads the
workspace to refresh authorization and prevent stale dashboard rendering.

This is functional smoke testing, not a new academic evaluation,
production certification or formal school trial.
