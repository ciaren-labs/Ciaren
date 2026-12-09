---
title: Webhook Trigger
description: Trigger Ciaren flow runs over HTTP from CI/CD, GitHub Actions, or Airflow with a secret-protected webhook, including retry-safe duplicate protection.
search: webhook trigger secret ci cd airflow pipeline http external automation
---

# Webhook Trigger

Ciaren exposes a `POST /api/flows/{flow_id}/trigger` endpoint that lets any
HTTP-capable system start a run with a single request — no knowledge of the full
REST API needed. Access is controlled by a pre-shared secret.

## Configuration

Set `CIAREN_WEBHOOK_SECRET` to any non-empty string before starting the server:

```bash
# .env file (recommended)
CIAREN_WEBHOOK_SECRET=my-strong-secret-here
```

or inline:

```bash
CIAREN_WEBHOOK_SECRET=my-strong-secret-here ciaren serve
```

When the variable is unset the trigger endpoint returns **404** — there is no
open trigger surface on a fresh install.

If Ciaren runs without `CIAREN_API_TOKEN` and callers use a non-loopback hostname,
add the exact hostname to the server's `CIAREN_TRUSTED_HOSTS`.

::: tip Generating a strong secret

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

:::

## Checking whether the webhook is active

```bash
curl http://localhost:8055/api/settings/webhook
# → {"configured": true}
```

The response never includes the secret itself.

## Triggering a run

Send a `POST` to `/api/flows/{flow_id}/trigger` with the secret in the
`X-Ciaren-Secret` header. The body is optional.

```bash
curl -X POST http://localhost:8055/api/flows/FLOW_ID/trigger \
  -H "X-Ciaren-Secret: my-strong-secret-here" \
  -H "Content-Type: application/json"
```

The endpoint **blocks until the run completes** and returns the full run object:

```json
{
  "id": "run-abc123",
  "flow_id": "FLOW_ID",
  "status": "success",
  "trigger": "webhook",
  "engine": "polars",
  "started_at": "2026-06-25T14:00:01",
  "finished_at": "2026-06-25T14:00:03",
  "output_location": "run-abc123/out1.csv",
  ...
}
```

Check `status` to know whether the run succeeded (`"success"`) or failed
(`"failed"`). On failure, `error_message` contains the reason.

## Passing options

```bash
curl -X POST http://localhost:8055/api/flows/FLOW_ID/trigger \
  -H "X-Ciaren-Secret: my-strong-secret-here" \
  -H "Content-Type: application/json" \
  -d '{
    "engine": "pandas",
    "parameters": { "date": "2026-06-25", "limit": 5000 }
  }'
```

| Field | Type | Description |
| --- | --- | --- |
| `engine` | `"polars"` \| `"pandas"` | Engine override for this run |
| `parameters` | object | [Flow-parameter](/guide/parameters) overrides (`name → value`) |

## Avoiding duplicate runs on retry

A client that retries a request it isn't sure landed (a timeout, a dropped
connection) risks starting the same run twice. Pass an `Idempotency-Key`
header with a value unique to that logical trigger (e.g. the CI job's run id):

```bash
curl -X POST http://localhost:8055/api/flows/FLOW_ID/trigger \
  -H "X-Ciaren-Secret: my-strong-secret-here" \
  -H "Idempotency-Key: ci-run-482910" \
  -H "Content-Type: application/json"
```

A second request with the same key (for the same flow) returns the **original**
run instead of starting a new one — safe to retry as many times as needed. A
different flow, or a request with no key at all, always starts a fresh run.
If the original run is still executing, a duplicate request returns its current
`running` status immediately. Only the request that starts the run waits for its
completion; retrying with the same key later returns the updated status.

## Error responses

| Status | Reason |
| --- | --- |
| `404` | `CIAREN_WEBHOOK_SECRET` is not configured |
| `403` | Secret header missing or invalid, or request rejected by the [local API checks](/api/rest-api#conventions) |
| `404` | Flow ID not found |

## GitHub Actions example

```yaml
- name: Trigger Ciaren pipeline
  run: |
    curl -f -X POST ${{ vars.CIAREN_URL }}/api/flows/${{ vars.FLOW_ID }}/trigger \
      -H "X-Ciaren-Secret: ${{ secrets.CIAREN_WEBHOOK_SECRET }}" \
      -H "Content-Type: application/json"
```

Store the server URL and flow ID as Actions variables, the secret as an Actions
secret.

## Airflow example

```python
from airflow.providers.http.operators.http import SimpleHttpOperator

trigger = SimpleHttpOperator(
    task_id="trigger_ciaren",
    method="POST",
    http_conn_id="ciaren_server",           # configured in Airflow connections
    endpoint=f"/api/flows/{FLOW_ID}/trigger",
    headers={"X-Ciaren-Secret": "{{ var.value.ciaren_webhook_secret }}"},
    response_check=lambda r: r.json()["status"] == "success",
)
```

## Security notes

- The secret is compared with `hmac.compare_digest` to prevent timing attacks.
- Use HTTPS in production so the secret is never sent in plain text.
- Rotate the secret by updating `CIAREN_WEBHOOK_SECRET` and restarting the
  server — all callers must update their copy simultaneously.

## See also

- [Python SDK](/guide/sdk) — a typed Python client wrapping this endpoint
- [Scheduling](/guide/scheduling) — cron-based triggers that don't need a caller
- [REST API: Runs](/api/runs) — the full runs API
- [Advanced Setup](/guide/advanced-setup) — the *outbound* failure-notification
  webhook (`CIAREN_NOTIFY_WEBHOOK_URL`), a separate, env-only setting that
  POSTs when a run fails or a schedule auto-disables — not configurable
  through the UI or REST API, to avoid making it an SSRF vector
