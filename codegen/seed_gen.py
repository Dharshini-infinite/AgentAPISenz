"""Idempotent seed-data scaffolding, shared logic for the Python generator
(dotnet's Data/SeedData.cs is rendered directly in dotnet_gen.py, since it
needs the C#-specific property-name/project-name context already computed
there). Always generated (subject to the ENABLE_MIGRATIONS_AND_SEED kill
switch) since the Foundry envelope carries no seed content of its own --
every row is synthetic, built from the same per-type sample values already
used for the generated tests.
"""

from .db_registry import RELATIONAL

SEED_ROW_COUNT = 3

SAMPLE_VALUES = {
    "int": lambda i: str(i),
    "string": lambda i: "\"Sample " + str(i) + "\"",
    "float": lambda i: str(1.5 * i),
    "bool": lambda i: "True",
    "datetime": lambda i: "datetime(2024, 1, " + str(i) + ")",
}


def _sample_row(spec, index: int) -> str:
    parts = []
    for f in spec.fields:
        if f.name == "id":
            continue
        value_fn = SAMPLE_VALUES.get(f.type, SAMPLE_VALUES["string"])
        parts.append("\"" + f.name + "\": " + value_fn(index))
    return "{" + ", ".join(parts) + "}"


def _needs_datetime_import(spec) -> bool:
    return any(f.type == "datetime" for f in spec.fields if f.name != "id")


def build_python_seed_file(spec, profile: dict) -> dict:
    rows = ",\n    ".join(_sample_row(spec, i) for i in range(1, SEED_ROW_COUNT + 1))
    datetime_import = "from datetime import datetime\n\n" if _needs_datetime_import(spec) else ""

    if profile["family"] == RELATIONAL:
        content = (
            datetime_import +
            "\"\"\"Idempotent seed script -- inserts a few starter " + spec.entity_plural + " rows if the table is empty.\n\n"
            "Run with: python -m app.data.seed\n\"\"\"\n\n"
            "from app.data.database import SessionLocal\n"
            "from app.repositories." + spec.entity_lower + "_repository import " + spec.entity_class + "Repository\n\n"
            "SEED_ROWS = [\n    " + rows + "\n]\n\n\n"
            "def seed():\n"
            "    db = SessionLocal()\n"
            "    try:\n"
            "        repository = " + spec.entity_class + "Repository(db)\n"
            "        if repository.list_all():\n"
            "            print(\"" + spec.entity_plural + " already has data -- skipping seed\")\n"
            "            return\n"
            "        for row in SEED_ROWS:\n"
            "            repository.create(row)\n"
            "        print(\"Seeded\", len(SEED_ROWS), \"" + spec.entity_plural + "\")\n"
            "    finally:\n"
            "        db.close()\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    seed()\n"
        )
    else:
        content = (
            datetime_import +
            "\"\"\"Idempotent seed script -- inserts a few starter " + spec.entity_plural + " documents if the collection is empty.\n\n"
            "Run with: python -m app.data.seed\n\"\"\"\n\n"
            "from app.data.database import get_collection\n"
            "from app.repositories." + spec.entity_lower + "_repository import " + spec.entity_class + "Repository\n\n"
            "SEED_ROWS = [\n    " + rows + "\n]\n\n\n"
            "def seed():\n"
            "    repository = " + spec.entity_class + "Repository(get_collection(\"" + spec.entity_plural + "\"))\n"
            "    if repository.list_all():\n"
            "        print(\"" + spec.entity_plural + " already has data -- skipping seed\")\n"
            "        return\n"
            "    for row in SEED_ROWS:\n"
            "        repository.create(row)\n"
            "    print(\"Seeded\", len(SEED_ROWS), \"" + spec.entity_plural + "\")\n\n\n"
            "if __name__ == \"__main__\":\n"
            "    seed()\n"
        )

    return {"path": "app/data/seed.py", "content": content}
