"""Type-mapping tables for entity fields across target languages."""

FIELD_TYPE_ALIASES = {
    "int": "int", "integer": "int",
    "string": "string", "str": "string", "text": "string", "varchar": "string",
    "float": "float", "double": "float", "decimal": "float", "number": "float",
    "bool": "bool", "boolean": "bool",
    "datetime": "datetime", "date": "datetime", "timestamp": "datetime",
}

PYTHON_FIELD_TYPES = {
    "int": {"py_type": "int", "sqlalchemy_type": "Integer"},
    "string": {"py_type": "str", "sqlalchemy_type": "String(255)"},
    "float": {"py_type": "float", "sqlalchemy_type": "Float"},
    "bool": {"py_type": "bool", "sqlalchemy_type": "Boolean"},
    "datetime": {"py_type": "datetime", "sqlalchemy_type": "DateTime"},
}

DOTNET_FIELD_TYPES = {
    "int": {"cs_type": "int"},
    "string": {"cs_type": "string"},
    "float": {"cs_type": "double"},
    "bool": {"cs_type": "bool"},
    "datetime": {"cs_type": "DateTime"},
}


def normalize_field_type(raw_type) -> str:
    key = str(raw_type or "").strip().lower()
    return FIELD_TYPE_ALIASES.get(key, "string")


def python_field_type(normalized_type: str) -> dict:
    return PYTHON_FIELD_TYPES.get(normalized_type, PYTHON_FIELD_TYPES["string"])


def dotnet_field_type(normalized_type: str) -> dict:
    return DOTNET_FIELD_TYPES.get(normalized_type, DOTNET_FIELD_TYPES["string"])


def relational_columns(fields):
    """Non-id fields as (name, sqlalchemy_type_str, nullable) tuples.

    Shared by the SQLAlchemy model renderer and the Alembic initial-revision
    renderer so the two can never drift out of sync with each other.
    """
    columns = []
    for f in fields:
        if f.name == "id":
            continue
        type_info = python_field_type(f.type)
        columns.append((f.name, type_info["sqlalchemy_type"], not f.required))
    return columns
