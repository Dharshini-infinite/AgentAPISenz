# Wiring CodegenBackendSenz to the deployed function

Live endpoint (already deployed, anonymous auth — no key required):
`https://codegen-backend-shruthi-bdbjgxgrakhad8dt.eastus-01.azurewebsites.net/api/generatebackendcode`

The function's `http_auth_level` was changed to `ANONYMOUS` (matching the pattern used by other
tools on this team's Foundry agents), so no function key or Foundry Connection is needed — the
endpoint can be called directly.

Every call also zips the generated project and uploads it to the shared **`senzailab` /
`tenant-sdlcaicoe`** container (matching the `gen-*.zip` / `scan-*.zip` convention used by the
other CodegenSenz agents), named `{scan_id}.zip`. The response includes a `blob_storage` field
with the upload status and direct URL.

Every relational-database backend also gets Alembic migration scaffolding, and every backend
(any language, any database) gets a small idempotent seed-data script -- see
**[Environment variables](#environment-variables)** below for how to turn this off.

## Environment variables

There are two distinct layers of configuration here — don't confuse them:

### 1. On this Azure Function itself (the code generator)

| Name | Default if unset | Purpose |
|---|---|---|
| `TENANT_BLOB_CONNECTION_STRING` | *(none — upload is skipped)* | Connection string for the `senzailab` storage account. Required for `blob_storage.status` to be `"uploaded"` instead of `"skipped"`. |
| `ENABLE_MIGRATIONS_AND_SEED` | `true` | **Operator-level kill switch.** Set to `false` to stop generating Alembic/EF-migration-equivalent files and the seed-data script for every request, globally. There is no per-request way to opt in/out of this (the Foundry envelope carries no such field) — this environment variable is the only control. |

**To set these when deploying to Azure** (Function App → Configuration → Application settings,
or via CLI):

```bash
az functionapp config appsettings set \
  --name <your-function-app-name> \
  --resource-group <your-resource-group> \
  --settings ENABLE_MIGRATIONS_AND_SEED=true TENANT_BLOB_CONNECTION_STRING="<connection-string>"
```

Or in the Azure Portal: **Function App → Settings → Environment variables → App settings → + Add**,
then **Apply** and let the app restart. Changing `ENABLE_MIGRATIONS_AND_SEED` takes effect on the
next request after restart — no redeploy needed.

### 2. On the *generated* backend project (only relevant once someone deploys the generated code)

These are unrelated to the function above — they're read by the scaffolded project itself, at
its own runtime:

| Name | Default | Purpose | Where |
|---|---|---|---|
| `AUTO_CREATE_SCHEMA` | `true` | Python + relational only. When `alembic upgrade head` is the intended schema owner for a real deployment, set to `false` in that project's own config so `main.py` doesn't also call `create_all()` and fight with Alembic over ownership. | generated `main.py` |
| `SEED_ON_STARTUP` | *(unset / off)* | Both languages. Seeding never happens automatically — set to `true` in that project's own config to run the seed script on boot. | generated `main.py` / `Program.cs` |

## 1. Configure the agent in Foundry

1. Open **Microsoft Foundry** > project **sdlcaiaicoe-project** > **Agents** > **CodegenBackendSenz**.
2. In **Instructions**, paste the contents of [agent_instructions.md](agent_instructions.md).
3. In **Tools**, click **Add** > **OpenAPI 3.0 specified tool** (Action).
   - Name: `generateBackendCode`
   - Description: `Generates a full CRUD backend scaffold (Python FastAPI or .NET ASP.NET Core) for one entity, given a natural-language request.`
   - Authentication method: **Anonymous**
   - Paste the contents of [openapi_schema.json](openapi_schema.json) into the schema box.
4. Click **Update tool** / **Save**, then **Save** the agent.

## 2. Test in the Foundry Playground

Try each of these in the chat panel and confirm the agent calls `generateBackendCode` and shows
generated files (check the "tool call" trace in the playground to confirm the request/response).
The generator produces **full CRUD** (list, get-by-id, create, update, delete) for both
languages, not just a stub:

- `Generate a Python FastAPI backend to manage products for an inventory system.`
  → expect `language: "python"`, files under `app/data`, `app/models`, `app/schemas`,
  `app/routes` — the routes file has `list_all` / `get_one` / `create` / `update` / `delete`.
- `Generate a .NET backend for managing customer orders.`
  → expect `language: "dotnet"`, files under `Models/`, `Controllers/`, `Dtos/`, `Data/` — the
  controller has `ListAll` / `GetById` / `Create` / `Update` / `Delete` actions.
- `Generate a Python FastAPI backend for a Booking management API with CRUD operations. Include unit tests.`
  → fully-specified, so the agent should call the tool directly (no clarifying questions) and
  return a `Booking` scaffold with full CRUD + `tests/test_booking_routes.py`.
- `I need a backend for tracking employees.` (no language given)
  → the agent should ask you to choose Python or .NET before calling the tool.
- `Generate a backend.` (no entity, no user_request)
  → the agent should ask clarifying questions rather than call the tool with empty input.

## 3. Test the raw endpoint in Postman

1. Import [postman_collection.json](postman_collection.json) into Postman.
2. Run **Generate Python (FastAPI) backend** → expect `200` with `language: "python"`, files
   under `app/...`, and `blob_storage.status: "uploaded"` with a `senzailab.blob.core.windows.net/tenant-sdlcaicoe/...` URL.
3. Run **Generate .NET (ASP.NET Core) backend** → expect `200` with `language: "dotnet"` and
   files under `Controllers/`, `Models/`, `Dtos/`, plus the same `blob_storage.status: "uploaded"`.
4. Run **Missing user_request (expect 400)** → expect `400` and `{"error": "user_request field is required"}` (no blob is uploaded on this path — it fails validation before any file generation).

No API key or auth header is needed for any of these — the function accepts anonymous requests.

To confirm a zip actually landed in storage (not just trusting the response), check Storage
Explorer or the portal: **senzailab** storage account → **tenant-sdlcaicoe** container → look for
`{scan_id}.zip` matching the `scan_id` from the response.

## 4. Local development & testing

### Unit tests (fast, no Azure Functions runtime needed)

The `codegen/` package (request normalization, both language generators, the DB/field/endpoint
registries) is plain Python with no Azure dependency, so it's covered by a standalone pytest
suite:

```bash
cd backend-codegen-function/backend-codegen-function
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/ -v
```

This covers: the enveloped request shape (including the exact Invoice/Postgres example this
project was built against) and the legacy flat-body shape, endpoint-subset selection (e.g. no
`get_one` route when `GET /invoices/{id}` isn't requested), both DB families (relational +
MongoDB) for both languages, the entity-name path-traversal sanitization, and the
`ENABLE_MIGRATIONS_AND_SEED` kill switch (files present when on, absent when off).

### Running the function itself locally

Requires [Azure Functions Core Tools](https://learn.microsoft.com/azure/azure-functions/functions-run-local).

```bash
cd backend-codegen-function/backend-codegen-function
pip install -r requirements.txt
func start
```

This reads `local.settings.json`, which already sets `ENABLE_MIGRATIONS_AND_SEED=true` and an
empty `TENANT_BLOB_CONNECTION_STRING` (blob upload will report `"status": "skipped"` locally
unless you fill in a real connection string — that's expected, not a failure).

Then, with `func start` running, hit the local endpoint directly:

```bash
curl -X POST http://localhost:7071/api/GenerateBackendCode \
  -H "Content-Type: application/json" \
  -d '{
        "tenant_id": "sdlcaicoe",
        "step_inputs": {
          "entity": "Invoice",
          "fields": [
            {"name": "customer_name", "type": "string", "required": true},
            {"name": "amount", "type": "float", "required": true}
          ],
          "database": "postgres",
          "language": "python",
          "endpoints": ["GET /invoices", "POST /invoices", "PUT /invoices/{id}", "DELETE /invoices/{id}"],
          "user_request": "Generate a minimal FastAPI Invoice backend"
        }
      }'
```

Confirm: `"status": "success"`, `"operations"` does **not** include `"get_one"`,
`"migrations_and_seed_enabled": true`, and the `files` array includes
`alembic/versions/0001_create_invoices_table.py` and `app/data/seed.py`.

To confirm the kill switch, stop `func start`, set `"ENABLE_MIGRATIONS_AND_SEED": "false"` in
`local.settings.json`, restart, and re-run the same `curl` — the response's `files` array should
now have no `alembic/` or `app/data/seed.py` entries, and `migrations_and_seed_enabled` should be
`false`.

Also import [postman_collection.json](postman_collection.json) and point its base URL at
`http://localhost:7071` instead of the deployed URL to run the same requests from Postman.

## 5. Deployment checklist

### Deploy from source — never from a pre-built zip

```bash
cd backend-codegen-function/backend-codegen-function
func azure functionapp publish <your-function-app-name> --python
```

This command re-zips **the current working directory** (respecting `.funcignore`) and builds
remotely — it does not read or reuse any zip file already sitting in this folder. That distinction
mattered here: this folder previously had a stale `function-package.zip` predating the `codegen/`
package entirely (just the old ~175-line monolithic `function_app.py` and an old `requirements.txt`
missing `azure-storage-blob`) — it's now been deleted, since uploading it as-is would have silently
reverted every feature in this document. `func azure functionapp publish` was never at risk from it
(it never reads pre-built zips), but if your team ever deploys via the Azure Portal's "Deploy from
Zip" or `az functionapp deployment source config-zip` (where a human manually picks a zip to
upload), always build that zip fresh from current source — never reuse or keep around an old one,
for exactly the reason this one had to go. `function-package.zip` is also now listed in
`.funcignore`, so if one ever reappears under that name it's excluded from `func pack`/publish
regardless.

### Pre-deploy: Application settings

`local.settings.json` is **never deployed** (Azure Functions tooling always excludes it) — every
setting it defines must also be set as an Application Setting on the target Function App, or the
function will run with different config than you tested locally.

Function App → Settings → Environment variables → App settings:

- [ ] `FUNCTIONS_WORKER_RUNTIME` = `python`
- [ ] `AzureWebJobsFeatureFlags` = `EnableWorkerIndexing`
- [ ] `PYTHON_ISOLATE_WORKER_DEPENDENCIES` = `1`
- [ ] `TENANT_BLOB_CONNECTION_STRING` = *(real connection string — omit only if you're fine with
      `blob_storage.status` reporting `"skipped"` on every request)*
- [ ] `ENABLE_MIGRATIONS_AND_SEED` = `true` (or `false` to disable Alembic/seed-data generation
      globally)

Or in one shot via CLI for the two settings this feature added:

```bash
az functionapp config appsettings set \
  --name <function-app-name> \
  --resource-group <resource-group> \
  --settings ENABLE_MIGRATIONS_AND_SEED=true TENANT_BLOB_CONNECTION_STRING="<connection-string>"
```

### Pre-deploy: sanity checks

- [ ] `pytest tests/ -v` passes locally (31 tests — pure `codegen/` logic, no Azure dependency)
- [ ] `func start` + the `curl` example above returns 200 with the expected `operations`/`database`/`files`
- [ ] Target Function App's configured Python version matches what you tested against (Function
      App → Configuration → General settings → Python version). Re-run the test suite under that
      exact version if it differs from your local interpreter.
- [ ] `function-package.zip` is not part of your deploy path (see above)

### Post-deploy verification

- [ ] Re-run the **"Generate via pipeline envelope (Postgres Invoice)"** Postman request against
      the deployed URL — expect 200 and the same file set as local testing produced
- [ ] `blob_storage.status` is `"uploaded"` (not `"skipped"`) if `TENANT_BLOB_CONNECTION_STRING` was set
- [ ] `migrations_and_seed_enabled` in the response matches what you set in Application Settings
