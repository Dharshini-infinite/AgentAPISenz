import json
import logging
from datetime import datetime, timezone
import uuid

import azure.functions as func

from codegen.blob_storage import upload_zip_to_blob
from codegen.db_registry import UnsupportedDatabaseError
from codegen.dotnet_gen import build_dotnet_files
from codegen.feature_flags import migrations_and_seed_enabled
from codegen.python_gen import build_python_files
from codegen.spec import SpecValidationError, normalize_request
from codegen.workspace import write_files_to_workspace

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


@app.route(route="GenerateBackendCode", methods=["POST"])
def generate_backend_code(req: func.HttpRequest) -> func.HttpResponse:
    try:
        return _generate_backend_code(req)
    except Exception:
        # Catches anything unexpected (a bug in a renderer, an unhandled edge
        # case) so callers always get a structured JSON error instead of the
        # Functions host's generic unhandled-exception response. Known
        # validation errors are still handled below with specific 400s --
        # this is only the fallback for genuine bugs.
        logging.exception("Unexpected error in GenerateBackendCode")
        return func.HttpResponse(
            json.dumps({"error": "Internal error while generating backend code"}),
            status_code=500,
            mimetype="application/json"
        )


def _generate_backend_code(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('GenerateBackendCode function triggered.')

    try:
        req_body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON in request body"}),
            status_code=400,
            mimetype="application/json"
        )

    try:
        spec = normalize_request(req_body)
    except SpecValidationError as exc:
        return func.HttpResponse(
            json.dumps({"error": str(exc)}),
            status_code=400,
            mimetype="application/json"
        )

    enable_migrations_and_seed = migrations_and_seed_enabled()

    try:
        if spec.language == "dotnet":
            files = build_dotnet_files(spec, enable_migrations_and_seed)
            test_marker = "Tests/"
        else:
            files = build_python_files(spec, enable_migrations_and_seed)
            test_marker = "test_"
    except UnsupportedDatabaseError as exc:
        return func.HttpResponse(
            json.dumps({"error": str(exc)}),
            status_code=400,
            mimetype="application/json"
        )

    scan_id = "scan-" + datetime.now(timezone.utc).strftime('%Y-%m-%d-%H%M%S') + "-" + uuid.uuid4().hex[:8]
    total_lines = sum(len(f['content'].split('\n')) for f in files)

    # Blob upload always happens; the workspace write is additive, for
    # chained pipeline steps that need the files on disk (e.g. a frontend
    # generator with a precondition on api_files_generated).
    blob_storage = upload_zip_to_blob(files, scan_id)
    workspace_result = write_files_to_workspace(files, spec.workspace_path)

    response = {
        "status": "success",
        "scan_id": scan_id,
        "tenant_id": spec.tenant_id,
        "summary": "Generated " + spec.language + " (" + spec.framework + ") backend code for " + spec.entity_class + " entity.",
        "language": spec.language,
        "framework": spec.framework,
        "database": spec.database,
        "entity_name": spec.entity_class,
        "operations": sorted(spec.operations),
        "lines_of_code": total_lines,
        "file_count": len(files),
        "validation": {
            "tests_present": spec.include_tests,
            "test_file_count": len([f for f in files if test_marker in f['path']])
        },
        "migrations_and_seed_enabled": enable_migrations_and_seed,
        "blob_storage": blob_storage,
        "workspace": workspace_result,
        # True whenever generation itself succeeded (independent of where the
        # files landed) -- this is the flag a chained downstream agent's
        # precondition (e.g. codegen_react_ui_senz's `api_files_generated`)
        # should check.
        "api_files_generated": True,
        "files": files
    }

    return func.HttpResponse(
        json.dumps(response, indent=2),
        status_code=200,
        mimetype="application/json"
    )
