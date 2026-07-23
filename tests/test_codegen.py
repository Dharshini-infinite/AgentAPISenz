"""Unit tests for the codegen/ package -- pure Python, no Azure Functions
runtime and no azure-storage-blob dependency required, so this suite runs
fast and in isolation. Run with: pytest tests/ -v (from this directory).
"""

import os

import pytest

from codegen.spec import SpecValidationError, normalize_request, to_pascal_case
from codegen.python_gen import build_python_files
from codegen.dotnet_gen import build_dotnet_files
from codegen.feature_flags import ENV_VAR_NAME, migrations_and_seed_enabled
from codegen.workspace import write_files_to_workspace

INVOICE_ENVELOPE = {
    "tenant_id": "sdlcaicoe",
    "step_inputs": {
        "entity": "Invoice",
        "fields": [
            {"name": "id", "type": "int"},
            {"name": "customer_name", "type": "string", "required": True},
            {"name": "amount", "type": "float", "required": True},
        ],
        "database": "postgres",
        "language": "python",
        "endpoints": ["GET /invoices", "POST /invoices", "PUT /invoices/{id}", "DELETE /invoices/{id}"],
        "framework": "fastapi",
        "entity_name": "Item",
        "include_tests": True,
        "user_request": "Generate a minimal FastAPI Invoice backend",
    },
    "user_request": "long chain narrative ... Cost ceiling: $3.0 USD ...",
    "prior_outputs": {},
    "workspace_path": None,
}


# ---------------------------------------------------------------------------
# Request normalization
# ---------------------------------------------------------------------------

def test_envelope_prefers_entity_over_entity_name():
    spec = normalize_request(INVOICE_ENVELOPE)
    assert spec.entity_class == "Invoice"  # not "Item" (step_inputs.entity_name)


def test_envelope_database_and_language():
    spec = normalize_request(INVOICE_ENVELOPE)
    assert spec.database == "postgres"
    assert spec.language == "python"
    assert spec.framework == "fastapi"


def test_envelope_endpoint_subset_excludes_get_one():
    spec = normalize_request(INVOICE_ENVELOPE)
    assert spec.operations == {"list", "create", "update", "delete"}
    assert "get_one" not in spec.operations


def test_legacy_flat_body_still_works():
    legacy = {"user_request": "Generate a backend for products", "entity_name": "Product", "include_tests": True}
    spec = normalize_request(legacy)
    assert spec.entity_class == "Product"
    assert spec.database == "sqlite"
    assert spec.operations == {"list", "get_one", "create", "update", "delete"}


def test_legacy_flat_body_missing_user_request_raises():
    with pytest.raises(SpecValidationError):
        normalize_request({"entity_name": "Product"})


def test_entity_name_path_traversal_is_sanitized():
    assert to_pascal_case("../../evil") == "Evil"
    assert to_pascal_case("") == "Item"


def test_long_top_level_user_request_is_truncated_in_description():
    huge_narrative = "x" * 5000
    envelope = {
        "step_inputs": {"entity": "Invoice", "database": "postgres", "language": "python"},
        "user_request": huge_narrative,
    }
    spec = normalize_request(envelope)
    assert len(spec.description) <= 303  # DESCRIPTION_MAX_LENGTH + "..."
    assert spec.description.endswith("...")


def test_short_description_is_not_truncated():
    spec = normalize_request(INVOICE_ENVELOPE)
    assert not spec.description.endswith("...")


# ---------------------------------------------------------------------------
# Python generator
# ---------------------------------------------------------------------------

def test_python_relational_model_imports_column():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    model = files["app/models/invoice.py"]
    assert "from sqlalchemy import Column" in model or "import Column" in model
    compile(model, "invoice.py", "exec")  # syntactically valid


def test_python_routes_omit_get_one_when_not_requested():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    routes = files["app/routes/invoice_routes.py"]
    assert "def get_one(" not in routes
    assert "def list_all(" in routes
    assert "def create(" in routes


def test_python_requirements_include_db_driver():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    assert "psycopg2-binary" in files["requirements.txt"]


def test_python_env_files_and_gitignore_present():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    assert "python-dotenv" in files["requirements.txt"]
    assert "load_dotenv()" in files["app/data/database.py"]
    assert files[".env"] == files[".env.example"]  # same non-secret local default
    assert "POSTGRES_CONNECTION_STRING=" in files[".env"]
    assert "AUTO_CREATE_SCHEMA=true" in files[".env"]
    assert ".env" in files[".gitignore"]


def test_python_env_omits_auto_create_schema_when_kill_switch_off():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec, enable_migrations_and_seed=False)}
    assert "AUTO_CREATE_SCHEMA" not in files[".env"]


def test_python_mongo_family_uses_document_repository():
    envelope = {
        "step_inputs": {
            "entity": "Order",
            "fields": [{"name": "customer", "type": "string", "required": True}],
            "database": "mongodb",
            "language": "python",
            "user_request": "x",
        }
    }
    spec = normalize_request(envelope)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    assert "pymongo" in files["requirements.txt"]
    assert "ObjectId" in files["app/repositories/order_repository.py"]
    assert files["app/models/order.py"].startswith("#")  # no ORM model for document storage


# --- migrations + seed (always on unless the kill switch says otherwise) ---

def test_python_relational_gets_alembic_and_seed_by_default():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    assert "alembic.ini" in files
    assert "alembic/env.py" in files
    assert "alembic/versions/0001_create_invoices_table.py" in files
    assert "app/data/seed.py" in files
    assert "alembic==1.13.2" in files["requirements.txt"]
    assert "AUTO_CREATE_SCHEMA" in files["main.py"]
    compile(files["alembic/versions/0001_create_invoices_table.py"], "0001.py", "exec")
    compile(files["app/data/seed.py"], "seed.py", "exec")


def test_python_mongo_gets_index_setup_and_seed_by_default():
    envelope = {
        "step_inputs": {
            "entity": "Order", "fields": [{"name": "customer", "type": "string", "required": True}],
            "database": "mongodb", "language": "python", "user_request": "x",
        }
    }
    spec = normalize_request(envelope)
    files = {f["path"]: f["content"] for f in build_python_files(spec)}
    assert "app/data/init_indexes.py" in files
    assert "app/data/seed.py" in files
    assert "init_indexes" in files["main.py"]


def test_kill_switch_off_removes_migrations_and_seed_python():
    spec = normalize_request(INVOICE_ENVELOPE)
    files = {f["path"]: f["content"] for f in build_python_files(spec, enable_migrations_and_seed=False)}
    assert "alembic.ini" not in files
    assert "app/data/seed.py" not in files
    assert "alembic" not in files["requirements.txt"]
    assert "AUTO_CREATE_SCHEMA" not in files["main.py"]
    assert "Base.metadata.create_all(bind=engine)" in files["main.py"]  # falls back to unconditional


# ---------------------------------------------------------------------------
# .NET generator
# ---------------------------------------------------------------------------

def test_dotnet_relational_ensures_schema_and_has_seed_data():
    envelope = {
        "step_inputs": {
            "entity": "Invoice",
            "fields": [{"name": "customer_name", "type": "string", "required": True}, {"name": "amount", "type": "float", "required": True}],
            "database": "postgres", "language": "dotnet",
            "endpoints": ["GET /invoices", "GET /invoices/{id}", "POST /invoices", "PUT /invoices/{id}", "DELETE /invoices/{id}"],
        }
    }
    spec = normalize_request(envelope)
    files = {f["path"]: f["content"] for f in build_dotnet_files(spec)}
    assert "dbContext.Database.EnsureCreated();" in files["Program.cs"]  # always present -- correctness fix
    assert "Data/SeedData.cs" in files
    assert "SEED_ON_STARTUP" in files["Program.cs"]
    assert "bin/" in files[".gitignore"]
    assert "appsettings.Development.json" in files[".gitignore"]


def test_dotnet_mongo_gets_ensure_indexes_and_seed_data():
    envelope = {
        "step_inputs": {
            "entity": "Order",
            "fields": [{"name": "customer", "type": "string", "required": True}],
            "database": "mongodb", "language": "dotnet",
        }
    }
    spec = normalize_request(envelope)
    files = {f["path"]: f["content"] for f in build_dotnet_files(spec)}
    assert "Data/EnsureIndexes.cs" in files
    assert "Data/SeedData.cs" in files
    assert "EnsureIndexes.Apply(database);" in files["Program.cs"]


def test_dotnet_kill_switch_off_still_ensures_schema_but_no_seed():
    envelope = {
        "step_inputs": {
            "entity": "Invoice",
            "fields": [{"name": "customer_name", "type": "string", "required": True}],
            "database": "postgres", "language": "dotnet",
        }
    }
    spec = normalize_request(envelope)
    files = {f["path"]: f["content"] for f in build_dotnet_files(spec, enable_migrations_and_seed=False)}
    assert "Data/SeedData.cs" not in files
    assert "SEED_ON_STARTUP" not in files["Program.cs"]
    assert "dbContext.Database.EnsureCreated();" in files["Program.cs"]  # unconditional, kill switch doesn't touch this


# ---------------------------------------------------------------------------
# Feature flag (operator kill switch)
# ---------------------------------------------------------------------------

def test_feature_flag_defaults_true_when_unset(monkeypatch):
    monkeypatch.delenv(ENV_VAR_NAME, raising=False)
    assert migrations_and_seed_enabled() is True


@pytest.mark.parametrize("value", ["false", "False", "0", "no", "off"])
def test_feature_flag_falsy_values_disable(monkeypatch, value):
    monkeypatch.setenv(ENV_VAR_NAME, value)
    assert migrations_and_seed_enabled() is False


@pytest.mark.parametrize("value", ["true", "True", "1", "yes", "anything-else"])
def test_feature_flag_other_values_enable(monkeypatch, value):
    monkeypatch.setenv(ENV_VAR_NAME, value)
    assert migrations_and_seed_enabled() is True


# ---------------------------------------------------------------------------
# Workspace write
# ---------------------------------------------------------------------------

def test_workspace_write_creates_nested_files(tmp_path):
    spec = normalize_request(INVOICE_ENVELOPE)
    files = build_python_files(spec)
    result = write_files_to_workspace(files, str(tmp_path))
    assert result["status"] == "written"
    assert (tmp_path / "app" / "models" / "invoice.py").exists()


def test_workspace_write_skipped_when_no_path():
    result = write_files_to_workspace([{"path": "a.py", "content": "x"}], None)
    assert result["status"] == "skipped"
