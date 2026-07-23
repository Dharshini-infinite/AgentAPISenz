"""Generates a layered FastAPI project (Controller/routes -> Service ->
Repository -> Model) for the given spec. The relational/document DB fork is
contained entirely inside the repository + data-module renderers; every
other layer is written once and works for both families.
"""

from .db_registry import RELATIONAL, get_db_profile
from .field_types import python_field_type, relational_columns
from .migrations_gen import build_alembic_files, build_mongo_index_files
from .seed_gen import build_python_seed_file

SAMPLE_VALUES = {
    "int": "1", "string": "\"Sample\"", "float": "1.5",
    "bool": "True", "datetime": "\"2024-01-01T00:00:00\"",
}


def _requirements_file(profile: dict, enable_migrations_and_seed: bool) -> str:
    lines = ["fastapi==0.111.0", "uvicorn==0.30.1"]
    if profile["family"] == RELATIONAL:
        lines.append("SQLAlchemy==2.0.30")
        if enable_migrations_and_seed:
            lines.append("alembic==1.13.2")
    lines += ["pydantic==2.7.4", "python-dotenv==1.0.1", "pytest==8.2.2", "httpx==0.27.0"]
    lines += profile.get("packages", [])
    return "\n".join(lines) + "\n"


def _readme(spec, profile, enable_migrations_and_seed: bool) -> str:
    lines = [
        "# " + spec.entity_class + " API\n\n",
        "Generated backend for: " + spec.description + "\n\n",
        "Database: " + spec.database + "\n",
        "Endpoints: " + ", ".join(sorted(spec.operations)) + "\n",
        "\n## Configuration\n\n"
        "`.env.example` documents the environment variable(s) this project reads (see\n"
        "app/data/database.py). Copy it to `.env` and adjust for your local setup --\n"
        "`.env` is already excluded via .gitignore. In Azure/production, set the same\n"
        "names as real Application Settings instead of relying on `.env`.\n",
    ]

    if enable_migrations_and_seed:
        if profile["family"] == RELATIONAL:
            lines.append(
                "\n## Migrations\n\n"
                "Schema is managed by Alembic (see alembic/). Run `alembic upgrade head` before\n"
                "first start against a real database. `AUTO_CREATE_SCHEMA` (default: true) also\n"
                "lets main.py create tables directly via SQLAlchemy for quick local use; set it\n"
                "to \"false\" once Alembic is your source of truth, to avoid the two fighting over\n"
                "schema ownership.\n\n"
                "## Seed data\n\n"
                "Run `python -m app.data.seed` to insert a few starter rows (skips if the table\n"
                "already has data).\n"
            )
        else:
            lines.append(
                "\n## Index setup\n\n"
                "MongoDB is schemaless, so there's no schema migration -- run\n"
                "`python -m app.data.init_indexes` once to ensure indexes exist.\n\n"
                "## Seed data\n\n"
                "Run `python -m app.data.seed` to insert a few starter documents (skips if the\n"
                "collection already has data).\n"
            )

    return "".join(lines)


def _database_module(profile: dict) -> str:
    if profile["family"] == RELATIONAL:
        connect_args = ", connect_args={\"check_same_thread\": False}" if profile["dialect"] == "sqlite" else ""
        return (
            "import os\n\n"
            "from dotenv import load_dotenv\n"
            "from sqlalchemy import create_engine\n"
            "from sqlalchemy.orm import declarative_base, sessionmaker\n\n"
            "load_dotenv()\n\n"
            "SQLALCHEMY_DATABASE_URL = os.environ.get(\"" + profile["env_var"] + "\", \"" + profile["default_local"] + "\")\n\n"
            "engine = create_engine(SQLALCHEMY_DATABASE_URL" + connect_args + ")\n"
            "SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)\n"
            "Base = declarative_base()\n\n\n"
            "def get_db():\n"
            "    db = SessionLocal()\n"
            "    try:\n"
            "        yield db\n"
            "    finally:\n"
            "        db.close()\n"
        )
    return (
        "import os\n\n"
        "from dotenv import load_dotenv\n"
        "from pymongo import MongoClient\n\n"
        "load_dotenv()\n\n"
        "MONGODB_CONNECTION_STRING = os.environ.get(\"" + profile["env_var"] + "\", \"" + profile["default_local"] + "\")\n"
        "MONGODB_DATABASE_NAME = os.environ.get(\"MONGODB_DATABASE_NAME\", \"app\")\n\n"
        "client = MongoClient(MONGODB_CONNECTION_STRING)\n"
        "database = client[MONGODB_DATABASE_NAME]\n\n\n"
        "def get_collection(name: str):\n"
        "    return database[name]\n"
    )


def _dotenv_content(spec, profile: dict, enable_migrations_and_seed: bool) -> str:
    lines = [
        "# Local development configuration for the " + spec.entity_class + " API.",
        "# This holds only the same non-secret local-dev default already used as a",
        "# fallback in app/data/database.py -- it is NOT a real credential. In",
        "# Azure/production, set these as real Application Settings instead, and if",
        "# you ever put a real credential in this file, keep it out of version",
        "# control (already excluded via .gitignore).",
        "",
        profile["env_var"] + "=" + profile["default_local"],
    ]
    if profile["family"] != RELATIONAL:
        lines.append("MONGODB_DATABASE_NAME=app")
    if profile["family"] == RELATIONAL and enable_migrations_and_seed:
        lines.append("AUTO_CREATE_SCHEMA=true")
    return "\n".join(lines) + "\n"


def _dotenv_files(spec, profile: dict, enable_migrations_and_seed: bool) -> list:
    content = _dotenv_content(spec, profile, enable_migrations_and_seed)
    return [
        {"path": ".env", "content": content},
        {"path": ".env.example", "content": content},
    ]


def _gitignore_file() -> str:
    return (
        "__pycache__/\n"
        "*.py[cod]\n"
        ".venv/\n"
        "venv/\n"
        ".env\n"
        "app.db\n"
        ".pytest_cache/\n"
    )


def _model_file(spec, profile) -> str:
    if profile["family"] != RELATIONAL:
        return (
            "# " + spec.entity_class + " is stored as a MongoDB document; see app/schemas for its shape.\n"
            "# Document storage has no ORM model -- validation happens via the Pydantic schemas.\n"
        )

    needed_types = {"Column", "Integer"}
    columns = ["    id = Column(Integer, primary_key=True)"]
    for name, sqlalchemy_type, nullable in relational_columns(spec.fields):
        needed_types.add(sqlalchemy_type.split("(")[0])
        columns.append("    " + name + " = Column(" + sqlalchemy_type + ", nullable=" + str(nullable) + ")")

    return (
        "from sqlalchemy import " + ", ".join(sorted(needed_types)) + "\n\n"
        "from app.data.database import Base\n\n\n"
        "class " + spec.entity_class + "(Base):\n"
        "    __tablename__ = \"" + spec.entity_plural + "\"\n"
        + "\n".join(columns) + "\n"
    )


def _schema_file(spec, profile) -> str:
    id_type = "int" if profile["family"] == RELATIONAL else "str"
    non_id_fields = [f for f in spec.fields if f.name != "id"]

    body_lines = []
    for f in non_id_fields:
        type_info = python_field_type(f.type)
        annotation = type_info["py_type"] if f.required else "Optional[" + type_info["py_type"] + "] = None"
        body_lines.append("    " + f.name + ": " + annotation)
    base_body = "\n".join(body_lines) if body_lines else "    pass"

    optional_import = "from typing import Optional\n\n" if any(not f.required for f in non_id_fields) else ""

    return (
        optional_import +
        "from pydantic import BaseModel, ConfigDict\n\n\n"
        "class " + spec.entity_class + "Base(BaseModel):\n" + base_body + "\n\n\n"
        "class " + spec.entity_class + "Create(" + spec.entity_class + "Base):\n    pass\n\n\n"
        "class " + spec.entity_class + "Update(" + spec.entity_class + "Base):\n    pass\n\n\n"
        "class " + spec.entity_class + "Response(" + spec.entity_class + "Base):\n"
        "    model_config = ConfigDict(from_attributes=True)\n\n"
        "    id: " + id_type + "\n"
    )


def _repository_file(spec, profile) -> str:
    entity = spec.entity_class
    if profile["family"] == RELATIONAL:
        return (
            "from typing import List, Optional\n\n"
            "from sqlalchemy.orm import Session\n\n"
            "from app.models." + spec.entity_lower + " import " + entity + "\n\n\n"
            "class " + entity + "Repository:\n"
            "    def __init__(self, db: Session):\n"
            "        self.db = db\n\n"
            "    def list_all(self) -> List[" + entity + "]:\n"
            "        return self.db.query(" + entity + ").all()\n\n"
            "    def get_by_id(self, item_id: int) -> Optional[" + entity + "]:\n"
            "        return self.db.query(" + entity + ").filter(" + entity + ".id == item_id).first()\n\n"
            "    def create(self, data: dict) -> " + entity + ":\n"
            "        item = " + entity + "(**data)\n"
            "        self.db.add(item)\n"
            "        self.db.commit()\n"
            "        self.db.refresh(item)\n"
            "        return item\n\n"
            "    def update(self, item: " + entity + ", data: dict) -> " + entity + ":\n"
            "        for key, value in data.items():\n"
            "            setattr(item, key, value)\n"
            "        self.db.commit()\n"
            "        self.db.refresh(item)\n"
            "        return item\n\n"
            "    def delete(self, item: " + entity + ") -> None:\n"
            "        self.db.delete(item)\n"
            "        self.db.commit()\n"
        )
    return (
        "from typing import List, Optional\n\n"
        "from bson import ObjectId\n"
        "from pymongo.collection import Collection\n\n\n"
        "class " + entity + "Repository:\n"
        "    def __init__(self, collection: Collection):\n"
        "        self.collection = collection\n\n"
        "    def list_all(self) -> List[dict]:\n"
        "        return list(self.collection.find())\n\n"
        "    def get_by_id(self, item_id: str) -> Optional[dict]:\n"
        "        if not ObjectId.is_valid(item_id):\n"
        "            return None\n"
        "        return self.collection.find_one({\"_id\": ObjectId(item_id)})\n\n"
        "    def create(self, data: dict) -> dict:\n"
        "        result = self.collection.insert_one(data)\n"
        "        return self.get_by_id(str(result.inserted_id))\n\n"
        "    def update(self, existing: dict, data: dict) -> dict:\n"
        "        self.collection.update_one({\"_id\": existing[\"_id\"]}, {\"$set\": data})\n"
        "        return self.get_by_id(str(existing[\"_id\"]))\n\n"
        "    def delete(self, existing: dict) -> None:\n"
        "        self.collection.delete_one({\"_id\": existing[\"_id\"]})\n"
    )


def _service_file(spec) -> str:
    entity = spec.entity_class
    return (
        "from app.repositories." + spec.entity_lower + "_repository import " + entity + "Repository\n\n\n"
        "class " + entity + "Service:\n"
        "    def __init__(self, repository: " + entity + "Repository):\n"
        "        self.repository = repository\n\n"
        "    def list_all(self):\n"
        "        return self.repository.list_all()\n\n"
        "    def get_by_id(self, item_id):\n"
        "        return self.repository.get_by_id(item_id)\n\n"
        "    def create(self, data: dict):\n"
        "        return self.repository.create(data)\n\n"
        "    def update(self, item_id, data: dict):\n"
        "        existing = self.repository.get_by_id(item_id)\n"
        "        if existing is None:\n"
        "            return None\n"
        "        return self.repository.update(existing, data)\n\n"
        "    def delete(self, item_id) -> bool:\n"
        "        existing = self.repository.get_by_id(item_id)\n"
        "        if existing is None:\n"
        "            return False\n"
        "        self.repository.delete(existing)\n"
        "        return True\n"
    )


def _routes_file(spec, profile) -> str:
    entity = spec.entity_class
    family = profile["family"]
    id_type = "int" if family == RELATIONAL else "str"

    def item_expr(var):
        return var if family == RELATIONAL else "_to_response(" + var + ")"

    parts = []
    parts.append("from typing import List\n\n")
    parts.append("from fastapi import APIRouter, Depends, HTTPException\n")
    if family == RELATIONAL:
        parts.append("from sqlalchemy.orm import Session\n\n")
        parts.append("from app.data.database import get_db\n")
    else:
        parts.append("\nfrom app.data.database import get_collection\n")
    parts.append("from app.repositories." + spec.entity_lower + "_repository import " + entity + "Repository\n")
    parts.append("from app.schemas." + spec.entity_lower + " import " + entity + "Create, " + entity + "Response, " + entity + "Update\n")
    parts.append("from app.services." + spec.entity_lower + "_service import " + entity + "Service\n\n")
    parts.append("router = APIRouter(prefix=\"/" + spec.entity_plural + "\", tags=[\"" + spec.entity_plural + "\"])\n\n\n")

    if family == RELATIONAL:
        parts.append(
            "def get_service(db: Session = Depends(get_db)) -> " + entity + "Service:\n"
            "    return " + entity + "Service(" + entity + "Repository(db))\n\n\n"
        )
    else:
        parts.append(
            "def get_service() -> " + entity + "Service:\n"
            "    return " + entity + "Service(" + entity + "Repository(get_collection(\"" + spec.entity_plural + "\")))\n\n\n"
            "def _to_response(doc: dict) -> dict:\n"
            "    result = dict(doc)\n"
            "    result[\"id\"] = str(result.pop(\"_id\"))\n"
            "    return result\n\n\n"
        )

    if "list" in spec.operations:
        return_expr = "return service.list_all()" if family == RELATIONAL else "return [_to_response(item) for item in service.list_all()]"
        parts.append(
            "@router.get(\"/\", response_model=List[" + entity + "Response])\n"
            "def list_all(service: " + entity + "Service = Depends(get_service)):\n"
            "    " + return_expr + "\n\n\n"
        )

    if "get_one" in spec.operations:
        parts.append(
            "@router.get(\"/{item_id}\", response_model=" + entity + "Response)\n"
            "def get_one(item_id: " + id_type + ", service: " + entity + "Service = Depends(get_service)):\n"
            "    item = service.get_by_id(item_id)\n"
            "    if item is None:\n"
            "        raise HTTPException(status_code=404, detail=\"" + entity + " not found\")\n"
            "    return " + item_expr("item") + "\n\n\n"
        )

    if "create" in spec.operations:
        parts.append(
            "@router.post(\"/\", response_model=" + entity + "Response, status_code=201)\n"
            "def create(payload: " + entity + "Create, service: " + entity + "Service = Depends(get_service)):\n"
            "    item = service.create(payload.model_dump())\n"
            "    return " + item_expr("item") + "\n\n\n"
        )

    if "update" in spec.operations:
        parts.append(
            "@router.put(\"/{item_id}\", response_model=" + entity + "Response)\n"
            "def update(item_id: " + id_type + ", payload: " + entity + "Update, service: " + entity + "Service = Depends(get_service)):\n"
            "    item = service.update(item_id, payload.model_dump())\n"
            "    if item is None:\n"
            "        raise HTTPException(status_code=404, detail=\"" + entity + " not found\")\n"
            "    return " + item_expr("item") + "\n\n\n"
        )

    if "delete" in spec.operations:
        parts.append(
            "@router.delete(\"/{item_id}\", status_code=204)\n"
            "def delete(item_id: " + id_type + ", service: " + entity + "Service = Depends(get_service)):\n"
            "    deleted = service.delete(item_id)\n"
            "    if not deleted:\n"
            "        raise HTTPException(status_code=404, detail=\"" + entity + " not found\")\n"
        )

    return "".join(parts).rstrip() + "\n"


def _main_file(spec, profile, enable_migrations_and_seed: bool) -> str:
    if profile["family"] == RELATIONAL:
        if enable_migrations_and_seed:
            # Alembic is generated alongside this project as the intended
            # schema owner for real deployments; AUTO_CREATE_SCHEMA (default
            # true) keeps create_all() available for quick local use, but can
            # be set to "false" once `alembic upgrade head` is being run as a
            # deploy step, so the two don't fight over schema ownership.
            create_schema_block = (
                "import os\n\n"
                "from fastapi import FastAPI\n\n"
                "from app.data.database import Base, engine\n"
                "from app.routes." + spec.entity_lower + "_routes import router\n\n"
                "if os.environ.get(\"AUTO_CREATE_SCHEMA\", \"true\").strip().lower() != \"false\":\n"
                "    Base.metadata.create_all(bind=engine)\n\n"
                "app = FastAPI(title=\"" + spec.entity_class + " API\")\n"
                "app.include_router(router, prefix=\"/api\")\n"
            )
            return create_schema_block
        return (
            "from fastapi import FastAPI\n\n"
            "from app.data.database import Base, engine\n"
            "from app.routes." + spec.entity_lower + "_routes import router\n\n"
            "Base.metadata.create_all(bind=engine)\n\n"
            "app = FastAPI(title=\"" + spec.entity_class + " API\")\n"
            "app.include_router(router, prefix=\"/api\")\n"
        )

    if enable_migrations_and_seed:
        return (
            "from fastapi import FastAPI\n\n"
            "from app.data.init_indexes import init_indexes\n"
            "from app.routes." + spec.entity_lower + "_routes import router\n\n"
            "init_indexes()\n\n"
            "app = FastAPI(title=\"" + spec.entity_class + " API\")\n"
            "app.include_router(router, prefix=\"/api\")\n"
        )
    return (
        "from fastapi import FastAPI\n\n"
        "from app.routes." + spec.entity_lower + "_routes import router\n\n"
        "app = FastAPI(title=\"" + spec.entity_class + " API\")\n"
        "app.include_router(router, prefix=\"/api\")\n"
    )


def _sample_payload(spec) -> str:
    parts = []
    for f in spec.fields:
        if f.name == "id":
            continue
        parts.append("\"" + f.name + "\": " + SAMPLE_VALUES.get(f.type, "\"Sample\""))
    return "{" + ", ".join(parts) + "}"


def _test_file(spec) -> str:
    payload = _sample_payload(spec)
    lines = [
        "from fastapi.testclient import TestClient\n\n",
        "from main import app\n\n",
        "client = TestClient(app)\n\n\n",
        "def test_crud_" + spec.entity_plural + "():\n",
    ]

    if "create" not in spec.operations:
        lines.append("    pass  # no create endpoint was requested; nothing to seed for a CRUD smoke test\n")
        return "".join(lines)

    lines.append("    create_resp = client.post(\"/api/" + spec.entity_plural + "/\", json=" + payload + ")\n")
    lines.append("    assert create_resp.status_code == 201\n")
    lines.append("    item_id = create_resp.json()[\"id\"]\n\n")

    if "list" in spec.operations:
        lines.append("    list_resp = client.get(\"/api/" + spec.entity_plural + "/\")\n")
        lines.append("    assert list_resp.status_code == 200\n")
        lines.append("    assert any(item[\"id\"] == item_id for item in list_resp.json())\n\n")

    if "get_one" in spec.operations:
        lines.append("    get_resp = client.get(\"/api/" + spec.entity_plural + "/\" + str(item_id))\n")
        lines.append("    assert get_resp.status_code == 200\n\n")

    if "update" in spec.operations:
        lines.append("    update_resp = client.put(\"/api/" + spec.entity_plural + "/\" + str(item_id), json=" + payload + ")\n")
        lines.append("    assert update_resp.status_code == 200\n\n")

    if "delete" in spec.operations:
        lines.append("    delete_resp = client.delete(\"/api/" + spec.entity_plural + "/\" + str(item_id))\n")
        lines.append("    assert delete_resp.status_code == 204\n")
        if "get_one" in spec.operations:
            lines.append("\n    missing_resp = client.get(\"/api/" + spec.entity_plural + "/\" + str(item_id))\n")
            lines.append("    assert missing_resp.status_code == 404\n")

    return "".join(lines)


def build_python_files(spec, enable_migrations_and_seed: bool = True) -> list:
    profile = get_db_profile("python", spec.database)

    files = [
        {"path": "requirements.txt", "content": _requirements_file(profile, enable_migrations_and_seed)},
        {"path": "README.md", "content": _readme(spec, profile, enable_migrations_and_seed)},
        {"path": ".gitignore", "content": _gitignore_file()},
        {"path": "main.py", "content": _main_file(spec, profile, enable_migrations_and_seed)},
        {"path": "app/data/database.py", "content": _database_module(profile)},
        {"path": "app/models/" + spec.entity_lower + ".py", "content": _model_file(spec, profile)},
        {"path": "app/schemas/" + spec.entity_lower + ".py", "content": _schema_file(spec, profile)},
        {"path": "app/repositories/" + spec.entity_lower + "_repository.py", "content": _repository_file(spec, profile)},
        {"path": "app/services/" + spec.entity_lower + "_service.py", "content": _service_file(spec)},
        {"path": "app/routes/" + spec.entity_lower + "_routes.py", "content": _routes_file(spec, profile)},
    ]

    files.extend(_dotenv_files(spec, profile, enable_migrations_and_seed))

    if spec.include_tests:
        files.append({"path": "tests/test_" + spec.entity_lower + "_routes.py", "content": _test_file(spec)})

    if enable_migrations_and_seed:
        if profile["family"] == RELATIONAL:
            files.extend(build_alembic_files(spec, profile))
        else:
            files.extend(build_mongo_index_files(spec))
        files.append(build_python_seed_file(spec, profile))

    return files
