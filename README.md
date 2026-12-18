# Enterprise AI Gateway

Local OpenAI-compatible API gateway using LiteLLM Proxy, Azure OpenAI, virtual
keys, and PostgreSQL. This repository does not provision or deploy Azure
resources; use an existing Azure OpenAI resource and deployment.

## Architecture

![Chat requests through LiteLLM, PostgreSQL, guardrails and Azure OpenAI](docs/architecture.svg)

[PNG](docs/architecture.png) · [Editable Graphviz source](docs/architecture.dot)

<details>
<summary>Phase 4 proposal — workload routing, retries, fallback and Redis</summary>

The checked-in configuration uses a single `azure-chat` route. This design
extends the flow between input and output checks. Personalized requests
bypass Redis. Only explicitly opted-in public FAQ requests can use it.

![Proposed cache and model routing flow](docs/phase-4.svg)

[PNG](docs/phase-4.png) · [Editable Graphviz source](docs/phase-4.dot)

</details>

## Requirements

- Docker Engine/Desktop with the Compose v2 plugin
- Python 3.10+ for the smoke-test helper
- An Azure OpenAI endpoint, API key, API version, and deployed model

## Configure

From the repository root, copy the template and edit `.env`:

```powershell
Copy-Item .env.example .env
```

Replace every placeholder in `.env`. Generate a unique gateway administrator
key and PostgreSQL password locally; these commands print random values (do not
commit them):

```powershell
python -c "import secrets; print('sk-' + secrets.token_urlsafe(32))"
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Set the generated values as `LITELLM_MASTER_KEY` and `POSTGRES_PASSWORD`.
Use the URL-safe password as shown (letters, digits, `_`, `-`) so the
PostgreSQL connection URL remains valid. Set:

- `AZURE_API_BASE` to your Azure OpenAI resource endpoint, e.g.
  `https://your-resource.openai.azure.com`
- `AZURE_OPENAI_MODEL` to `azure/<your-deployment-name>` (the deployment name
  configured in Azure)
- `AZURE_API_VERSION` to an API version supported by your Azure resource
- `AZURE_API_KEY` to the resource key

`.env` is ignored by Git. Never put real credentials in `.env.example`, source
control, issue reports, or shell transcripts. Local Docker administrators can
inspect container environment variables, so restrict access to this machine.

## Start

Validate Compose configuration and start the services:

```powershell
docker compose --env-file .env config --quiet
docker compose up -d --build
docker compose ps
```

PostgreSQL has a health check and LiteLLM waits for it before starting. The
gateway is published only on `127.0.0.1:4000`; PostgreSQL is not published to
the host. The named `postgres_data` volume persists across ordinary stops and
container recreation. LiteLLM's readiness health check is
`http://127.0.0.1:4000/health/readiness`.

Follow startup logs if needed:

```powershell
docker compose logs -f litellm
```

## Create and use a virtual key

Use the administrator key from `.env` to create a client key restricted to
the `azure-chat` model alias. The example applies a $5 spend budget plus
per-minute request and token limits:

```powershell
$admin = (Get-Content .env | Where-Object { $_ -like 'LITELLM_MASTER_KEY=*' }) -replace '^LITELLM_MASTER_KEY=', ''
curl.exe --fail-with-body --silent --show-error `
  -X POST http://127.0.0.1:4000/key/generate `
  -H "Authorization: Bearer $admin" `
  -H "Content-Type: application/json" `
  -d '{"models":["azure-chat"],"max_budget":5,"rpm_limit":60,"tpm_limit":10000}'
```

The response contains the newly generated virtual key. Store it securely: it is
a client credential and should not be committed or pasted into logs. The
administrator key is for management only; use the generated virtual key for
gateway calls. For example, set it for the current PowerShell session and send
a chat completion (this makes an Azure OpenAI request and may incur charges):

```powershell
$env:LITELLM_VIRTUAL_KEY = '<generated-key>'
curl.exe --fail-with-body --silent --show-error `
  -X POST http://127.0.0.1:4000/v1/chat/completions `
  -H "Authorization: Bearer $env:LITELLM_VIRTUAL_KEY" `
  -H "Content-Type: application/json" `
  -d '{"model":"azure-chat","messages":[{"role":"user","content":"Reply with OK"}]}'
```

The LiteLLM admin API also supports virtual-key inspection and revocation
through `POST /key/info` and `POST /key/delete`, authenticated with the
administrator key. Rotate client keys independently from the Azure credential.

## Test

Run local readiness and authentication-rejection checks:

```powershell
python scripts/smoke-test.py
```

The helper checks readiness, missing-key rejection, and invalid-key rejection.
To also validate a generated client key against the model-list endpoint:

```powershell
$env:LITELLM_VIRTUAL_KEY = '<generated-key>'
python scripts/smoke-test.py
```

To confirm live Azure routing, use the chat-completion example above; it sends
a billable upstream request. Additional direct probes:

```powershell
curl.exe --fail-with-body http://127.0.0.1:4000/health/readiness
curl.exe --fail-with-body http://127.0.0.1:4000/health/liveliness
curl.exe -i http://127.0.0.1:4000/v1/models
```

The last request deliberately has no key and should return HTTP 401. The
administrator key can list models with `Authorization: Bearer <admin-key>`,
but ordinary clients should use their scoped virtual key.

## Stop, restart, and reset

Stop containers without deleting persistent PostgreSQL data:

```powershell
docker compose down
```

Start them again with `docker compose up -d`. To permanently remove the local
database, including virtual keys and usage records, stop the stack and remove
the named volume:

```powershell
docker compose down
docker compose down --volumes
```

The second command is destructive and cannot be undone. Remove `.env` manually
when you no longer need the local credentials.

## Chat guardrails

The callback list in `config/litellm/config.yaml` runs in this order.

1. [RequestContext](src/context/request_context.py) sets the correlation ID and application name.
2. [GuardrailHook](src/guardrails/guardrail_hook.py) applies the [policies](src/guardrails/policies.py) to inputs and validates structured
   outputs before returning them. It emits its own rejection events.
3. [ResponseLogger](src/logger/response_logger.py) records telemetry and optional debug content.

Keep the guardrail ahead of content logging. Removing the response logger
leaves both input and output checks active.

The gateway checks chat completion messages before forwarding them or
writing debug request logs. It replaces common email addresses and phone
numbers with `[EMAIL]` and `[PHONE]`. It rejects common English instructions
to override prior rules or reveal system prompts. These are pattern checks.
They can miss sensitive data or attacks and can flag legitimate content.
They do not inspect image pixels, tool arguments, other API formats, or
model output for PII. Keep content logging disabled for real user data.

| Compose setting | Default | Scope |
|---|---:|---|
| `GATEWAY_MAX_REQUEST_MB` | 12 | MiB of serialized request JSON, including base64 photos |
| `GATEWAY_MAX_INPUT_TOKENS` | 16000 | Estimated GPT-4o text tokens including tool definitions and response format |
| `GATEWAY_MAX_OUTPUT_TOKENS` | 4096 | Default and ceiling for a single completion |

Set positive integers in `.env` and recreate LiteLLM after changing them.
Image tokens are excluded. The size check runs after parsing, so use an
ingress body limit as well for public deployments. Supported multipart
inputs are text and image URLs. Requests must use one completion.

For non-streaming requests, send `response_format={"type":"json_object"}`
to require a JSON object or use a schema, for example

```json
{
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "score",
      "schema": {
        "type": "object",
        "properties": {"score": {"type": "integer", "minimum": 1, "maximum": 10}},
        "required": ["score"],
        "additionalProperties": false
      }
    }
  }
}
```

The gateway supports a subset of JSON Schema including primitive types,
objects, arrays, bounds, enums and constants. It rejects references,
regular expressions, combinators and structured streaming requests.
Invalid structured output fails with HTTP 502. Input policy violations
return 400 or 413. Look for `guardrail_rejection` events with the request
correlation ID. Run guardrail tests with the same Docker command below,
substituting `tests/test_guardrails.py` for the logger test file.

## Gateway logs

Run `docker compose up -d --build litellm` to apply the logger, then
`docker compose logs -f --no-log-prefix litellm` to follow stdout.
Each `llm_completion` JSON line describes a successful or failed model call.
It includes UTC time, correlation ID, application, model, provider, latency
in milliseconds, token counts, USD cost and error type when available.
Missing measurements are null. Retries may produce multiple events.

Send `X-Application-Name: meal-intelligence-coach` and an opaque
`X-Correlation-ID` with chat requests. The gateway generates a UUID when
the ID is missing or invalid and returns it in `X-Correlation-ID` when the
proxy response hook runs. Labels start with a letter or digit and accept
ASCII letters, digits, dots, underscores, colons and hyphens up to 128
characters. Application falls back to the key alias or `unknown`.
These labels are caller supplied. Keep personal data and secrets out of
them and use authenticated key identity for billing.

LiteLLM message redaction is enabled. For synthetic debugging only, set
`LOG_LLM_REQUEST=true` or `LOG_LLM_RESPONSE=true` in `.env` and recreate
the gateway. Both default to false. These independent hooks write separate
`llm_request` (messages, including any images) and `llm_response` (choices
from non-streaming chat responses) lines. They may expose sensitive data.
Turn both off and recreate the gateway after debugging.

Run the callback tests against the built image in PowerShell with
`Get-Content -Raw tests/test_response_logger.py | docker run --rm -i --network none -e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python enterprise-ai-gateway:local -`.

## Operational notes

- Only LiteLLM is host-published and it is bound to loopback. PostgreSQL is on
  a private Compose network; the gateway has a separate network for Azure
  OpenAI egress.
- LiteLLM stores keys, budgets, and usage data in PostgreSQL.
- The administrator key is provisioned from the local environment and is not
  intended for client applications. Restrict key-generation permissions to
  local operators.
- Review logs with `docker compose logs`; never include authorization headers
  or `.env` contents in shared logs or support requests.
- Compose builds `enterprise-ai-gateway:local` from the Dockerfile. It packages
  the Python hooks in `src/` and the proxy configuration. Run
  `docker compose up -d --build litellm` after editing either. Compose injects
  secrets at runtime. The build context excludes `.env`.
- The LiteLLM base image is pinned to `1.113.7`; PostgreSQL is pinned to
  `16.4-alpine`. Review and deliberately update these tags during maintenance.
