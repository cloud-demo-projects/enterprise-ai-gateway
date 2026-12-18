# Integration hand-off

## Backend

- Project folder: repository root
- Service: LiteLLM Proxy container (`litellm` in `docker-compose.yml`)
- Run: `docker compose up -d`
- Port: `4000` (host loopback only)
- Build: none; Compose pulls pinned images
- Health: `GET /health/readiness`; liveness: `GET /health/liveliness`

## Frontend

- None (API-only project); no frontend build/dev commands or mock files.

## API routes

- `GET /health/readiness`
- `GET /health/liveliness`
- `GET /v1/models`
- `POST /v1/chat/completions`
- `POST /key/generate` (administrator)
- `POST /key/info` (administrator)
- `POST /key/delete` (administrator)

## Database

- PostgreSQL 16, Compose service `postgres`, named volume `postgres_data`
- Connection variables: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`;
  gateway `DATABASE_URL` is assembled by Compose
- LiteLLM manages its own schema on startup; no project migration tool or
  application schema is present
- NO seed data

## Shared types and services

- Shared types: none
- Essential: LiteLLM Proxy, PostgreSQL, Azure OpenAI upstream (external)
- Enhancement: none
