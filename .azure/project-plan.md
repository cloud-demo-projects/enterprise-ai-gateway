# Enterprise AI Gateway — Project Plan

**Status:** Approved
**Created:** 2026-12-18
**Mode:** Interactive

## 1. Executive Summary

Build a local, production-oriented AI gateway for the **Enterprise AI Gateway** project. The gateway exposes an OpenAI-compatible API, routes client requests to Azure OpenAI, and authenticates applications and developers with LiteLLM virtual keys.

The implementation is an API-only service. It runs locally through Docker Compose and uses:

- LiteLLM Proxy as the gateway/runtime
- Python as the implementation language
- Azure OpenAI as the model provider
- LiteLLM virtual keys for API authentication
- PostgreSQL for persistent gateway state
- Docker Compose for local orchestration

No end-user sign-in, user account system, identity-provider integration, or Azure cloud deployment is included.

## 2. Goals and Scope

### In Scope

- A Docker Compose stack for local development
- LiteLLM Proxy with an OpenAI-compatible HTTP API
- Azure OpenAI provider configuration
- Virtual-key creation and administration through LiteLLM
- Provider/model routing based on deployment configuration
- Virtual-key authentication for gateway requests
- Key-level budgets and per-key rate limits
- Request usage and spend logging
- PostgreSQL persistence for LiteLLM state
- Health, readiness, and basic operational endpoints
- Environment-variable-based secrets configuration
- Local setup documentation and example configuration
- Docker volumes for durable PostgreSQL data

### Out of Scope

- Microsoft Entra ID or another end-user identity provider
- Azure App Service, Container Apps, AKS, or Azure resource provisioning
- Public internet deployment
- A browser UI or end-user dashboard
- Azure Functions or Azure-specific serverless hosting
- A separate application frontend
- A separate customer-facing billing or subscription system

## 3. Architecture

### Runtime Topology

```text
Client application
        |
        | Authorization: Bearer <LiteLLM virtual key>
        v
LiteLLM Proxy container
        |
        +-----------------> PostgreSQL container
        |
        +-----------------> Azure OpenAI API
                            (external provider)
```

The LiteLLM container is the only application-facing service. PostgreSQL stores gateway configuration and operational state. Azure OpenAI credentials are provider credentials and are never exposed to clients.

Docker Compose should support a complete local startup with service dependencies and health checks. PostgreSQL should start before the gateway and LiteLLM should wait until PostgreSQL reports healthy.

### Repository Layout

- `docker-compose.yml` — local service orchestration
- `config/litellm/config.yaml` — model/provider routing and LiteLLM policies
- `.env.example` — required and optional environment-variable names
- `init-db/` — optional PostgreSQL bootstrap assets
- `scripts/` — setup and smoke-test helpers
- `README.md` — installation, startup, key management, and testing instructions

## 4. Services

### LiteLLM Gateway

**Service ID:** `gateway`
**Runtime:** Python container running LiteLLM Proxy
**Interface:** HTTP REST, OpenAI-compatible API
**Framework:** LiteLLM Proxy

Responsibilities:

- Accept API requests from local clients
- Validate LiteLLM virtual keys
- Route supported model aliases to configured Azure OpenAI deployments
- Enforce virtual-key budgets and rate limits
- Record usage and operational logs
- Persist key and usage state through PostgreSQL
- Expose health and readiness information

### PostgreSQL

**Purpose:** persistent LiteLLM state

Expected state includes virtual keys, budgets, usage records, and other data required by LiteLLM for local operation. PostgreSQL credentials and gateway database names must come from local environment configuration.

### Azure OpenAI

**Purpose:** upstream model provider

Azure OpenAI remains external to the local Docker Compose deployment. The LiteLLM model configuration maps public model aliases to configured Azure OpenAI deployment names and endpoints.

## 5. Data Stores

**Primary store:** PostgreSQL

PostgreSQL is required for persistent LiteLLM virtual-key, budget, and usage state. A named Docker volume provides durable local data across container restarts.

Redis is not selected for the initial implementation. It may be introduced later if distributed rate-limit coordination or response caching becomes a requirement.

The project stores no media, documents, or uploaded files, so Azure Blob Storage is not required.

## 6. Design System & UI

**Component Library:** None — API-only service

There is no browser UI or interactive frontend. The public contract is HTTP and JSON. Documentation and examples use plain Markdown and command-line tools. API payloads and error responses should follow LiteLLM and OpenAI-compatible conventions.

## 7. API and Integration

### Authentication

Clients authenticate to LiteLLM with virtual keys:

```text
Authorization: Bearer <LiteLLM virtual key>
```

LiteLLM virtual keys must be scoped to:

- Allowed model aliases or deployments
- Optional spend budgets
- Optional request or token rate limits
- Optional expiration or rotation policy

Virtual-key management is an administrative LiteLLM operation. These keys are distinct from the Azure OpenAI credential.

### Azure OpenAI Routing

The LiteLLM configuration must define model aliases and their Azure OpenAI targets. Configuration values include:

- Azure OpenAI endpoint
- Azure OpenAI API version
- Azure OpenAI deployment name
- Azure OpenAI credential

The upstream credential must be supplied through environment variables or Docker secrets and must not be committed to source control or returned in API responses.

### Core Gateway Operations

- OpenAI-compatible chat completion requests
- OpenAI-compatible model listing where supported
- Virtual-key validation
- Model alias routing
- Usage and spend tracking
- Budget and rate-limit enforcement
- Health and readiness checks

## 8. Security and Compliance

- Keep Azure OpenAI credentials out of source control.
- Provide `.env.example` only; local `.env` values remain untracked.
- Use Docker secrets or environment-variable injection for local credentials.
- Restrict virtual-key creation to the local administrator.
- Do not log authorization headers or complete provider credentials.
- Log enough metadata for correlation and usage analysis without persisting sensitive prompt or response content unless explicitly required.
- Use HTTPS at any future external boundary; local Docker Compose may use HTTP.
- Pin LiteLLM and PostgreSQL container versions or digest/image tags when creating the implementation.
- Use a non-public Docker network unless host access is explicitly needed.
- Use a separate local PostgreSQL volume and credentials from any production environment.
- Rotate Azure OpenAI credentials and LiteLLM virtual keys independently.

## 9. Deployment

**Deployment target:** Local Docker Compose only

### Compose Services

- `litellm` — LiteLLM Proxy gateway
- `postgres` — PostgreSQL database

Optional Redis may be added only in a later revision; it is not required for the initial scope.

### Startup Contract

The implementation should support:

- One command to start the stack
- Health checks for PostgreSQL and LiteLLM
- PostgreSQL startup ordering
- Durable local database state
- A documented stop and restart workflow
- A documented database-volume reset workflow
- One smoke-test command or curl example

## 10. Validation and Implementation Plan

### Implementation Sequence

1. Create Docker Compose configuration for LiteLLM and PostgreSQL.
2. Add LiteLLM YAML configuration for Azure OpenAI routing.
3. Add environment-variable templates and local secret handling.
4. Configure PostgreSQL persistence and LiteLLM startup dependencies.
5. Add virtual-key setup instructions and examples.
6. Add key budget and rate-limit configuration examples.
7. Add health checks and startup readiness behavior.
8. Add usage logging configuration and local verification steps.
9. Add curl-based smoke tests for health, authentication, model routing, and rejection cases.
10. Document setup, shutdown, reset, troubleshooting, and key rotation.

### Acceptance Criteria

- `docker compose up` starts both required services successfully.
- PostgreSQL state survives an ordinary container restart.
- LiteLLM health is ready only after the database is available.
- A valid LiteLLM virtual key can call a configured Azure OpenAI model.
- A missing or invalid virtual key receives an authentication failure.
- A key is not able to use a model outside its configured scope.
- A key-level budget or rate limit is enforced according to LiteLLM configuration.
- Azure OpenAI credentials are not exposed through logs or API responses.
- An invalid provider configuration produces a clear startup or request error.
- README instructions are sufficient to start and smoke-test the gateway locally.

