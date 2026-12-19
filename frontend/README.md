# Learning Intelligence Web

React and TypeScript frontend for Learning Intelligence.

## Local development

Requires Node.js 24.15.0 and the configured backend services running through Docker Compose.

From the frontend directory:

```bash
npm ci
npm run lint
npm run build
npm run dev
```

Open http://localhost:3000.

## Docker deployment

From the repository root, with backend services configured:

```bash
docker compose build frontend
docker compose up -d frontend
```

The production React build is served by unprivileged Nginx.

The container uses port 8080 internally and port 3000 locally.

Stop the frontend container before running Vite:

```bash
docker compose stop frontend
```

## Authentication

- Keycloak realm: learning-intelligence
- Public client: learning-intelligence-web
- Authorization Code flow with PKCE S256
- Access tokens held in memory

## Implemented functionality

- Authenticated learner selection
- Learning context navigation
- Published curriculum browsing
- Canonical skill progress
- On-demand learning pace predictions
- Explicit prediction abstention and unavailable states

The backend services remain authoritative for authentication, authorization, progress calculation and criterion attainment.