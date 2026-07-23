"""Alembic scaffolding for relational Python backends, and the lightweight
document-storage equivalent (index setup) for MongoDB.

Always generated for every request (subject to the ENABLE_MIGRATIONS_AND_SEED
kill switch in feature_flags.py) since the Foundry envelope has no per-request
field to opt in or out. The initial revision is hand-written to match the
SQLAlchemy model exactly (via field_types.relational_columns) rather than
produced with `alembic revision --autogenerate`, since there is no live
database to diff against at code-generation time.
"""

from .field_types import relational_columns

_SCRIPT_MAKO = (
    "\"\"\"${message}\n\n"
    "Revision ID: ${up_revision}\n"
    "Revises: ${down_revision | comma,n}\n"
    "Create Date: ${create_date}\n\n"
    "\"\"\"\n"
    "from alembic import op\n"
    "import sqlalchemy as sa\n"
    "${imports if imports else \"\"}\n\n"
    "# revision identifiers, used by Alembic.\n"
    "revision = ${repr(up_revision)}\n"
    "down_revision = ${repr(down_revision)}\n"
    "branch_labels = ${repr(branch_labels)}\n"
    "depends_on = ${repr(depends_on)}\n\n\n"
    "def upgrade():\n"
    "    ${upgrades if upgrades else \"pass\"}\n\n\n"
    "def downgrade():\n"
    "    ${downgrades if downgrades else \"pass\"}\n"
)


def _alembic_ini(profile: dict) -> str:
    return (
        "[alembic]\n"
        "script_location = alembic\n"
        "prepend_sys_path = .\n"
        "; sqlalchemy.url is intentionally left blank here -- alembic/env.py reads\n"
        "; the real connection string from " + profile["env_var"] + " at runtime,\n"
        "; the same env var the app itself uses, so migrations and the app can\n"
        "; never point at different databases.\n"
        "sqlalchemy.url =\n\n"
        "[loggers]\n"
        "keys = root,sqlalchemy,alembic\n\n"
        "[handlers]\n"
        "keys = console\n\n"
        "[formatters]\n"
        "keys = generic\n\n"
        "[logger_root]\n"
        "level = WARN\n"
        "handlers = console\n\n"
        "[logger_sqlalchemy]\n"
        "level = WARN\n"
        "handlers =\n"
        "qualname = sqlalchemy.engine\n\n"
        "[logger_alembic]\n"
        "level = INFO\n"
        "handlers =\n"
        "qualname = alembic\n\n"
        "[handler_console]\n"
        "class = StreamHandler\n"
        "args = (sys.stderr,)\n"
        "level = NOTSET\n"
        "formatter = generic\n\n"
        "[formatter_generic]\n"
        "format = %(levelname)-5.5s [%(name)s] %(message)s\n"
        "datefmt = %H:%M:%S\n"
    )


def _env_py(spec, profile: dict) -> str:
    return (
        "import os\n"
        "from logging.config import fileConfig\n\n"
        "from alembic import context\n"
        "from sqlalchemy import engine_from_config, pool\n\n"
        "from app.data.database import Base\n"
        "from app.models." + spec.entity_lower + " import " + spec.entity_class + "  # noqa: F401 -- registers the table on Base.metadata\n\n"
        "config = context.config\n\n"
        "if config.config_file_name is not None:\n"
        "    fileConfig(config.config_file_name)\n\n"
        "target_metadata = Base.metadata\n\n\n"
        "def get_url():\n"
        "    return os.environ.get(\"" + profile["env_var"] + "\", \"" + profile["default_local"] + "\")\n\n\n"
        "def run_migrations_offline():\n"
        "    context.configure(url=get_url(), target_metadata=target_metadata, literal_binds=True)\n"
        "    with context.begin_transaction():\n"
        "        context.run_migrations()\n\n\n"
        "def run_migrations_online():\n"
        "    configuration = config.get_section(config.config_ini_section) or {}\n"
        "    configuration[\"sqlalchemy.url\"] = get_url()\n"
        "    connectable = engine_from_config(configuration, prefix=\"sqlalchemy.\", poolclass=pool.NullPool)\n\n"
        "    with connectable.connect() as connection:\n"
        "        context.configure(connection=connection, target_metadata=target_metadata)\n"
        "        with context.begin_transaction():\n"
        "            context.run_migrations()\n\n\n"
        "if context.is_offline_mode():\n"
        "    run_migrations_offline()\n"
        "else:\n"
        "    run_migrations_online()\n"
    )


def _initial_revision_file(spec) -> str:
    columns = relational_columns(spec.fields)
    column_lines = ["        sa.Column(\"id\", sa.Integer(), primary_key=True),"]
    for name, sqlalchemy_type, nullable in columns:
        column_lines.append(
            "        sa.Column(\"" + name + "\", sa." + sqlalchemy_type + ", nullable=" + str(nullable) + "),"
        )
    columns_block = "\n".join(column_lines)

    return (
        "\"\"\"create " + spec.entity_plural + " table\n\n"
        "Revision ID: 0001\n"
        "Revises:\n"
        "\"\"\"\n"
        "from alembic import op\n"
        "import sqlalchemy as sa\n\n\n"
        "revision = \"0001\"\n"
        "down_revision = None\n"
        "branch_labels = None\n"
        "depends_on = None\n\n\n"
        "def upgrade():\n"
        "    op.create_table(\n"
        "        \"" + spec.entity_plural + "\",\n"
        + columns_block + "\n"
        "    )\n\n\n"
        "def downgrade():\n"
        "    op.drop_table(\"" + spec.entity_plural + "\")\n"
    )


def build_alembic_files(spec, profile: dict) -> list:
    return [
        {"path": "alembic.ini", "content": _alembic_ini(profile)},
        {"path": "alembic/env.py", "content": _env_py(spec, profile)},
        {"path": "alembic/script.py.mako", "content": _SCRIPT_MAKO},
        {"path": "alembic/versions/0001_create_" + spec.entity_plural + "_table.py", "content": _initial_revision_file(spec)},
    ]


def build_mongo_index_files(spec) -> list:
    content = (
        "\"\"\"Index setup for the " + spec.entity_plural + " collection -- the MongoDB\n"
        "equivalent of the Alembic migration a relational backend gets.\n\n"
        "MongoDB is schemaless and already maintains a unique index on _id\n"
        "automatically, so there is nothing this needs to do out of the box. As\n"
        "real query patterns emerge, add indexes here, e.g.:\n\n"
        "    collection.create_index(\"customer_name\")\n"
        "    collection.create_index([(\"customer_name\", 1)], unique=True)\n\n"
        "Run with: python -m app.data.init_indexes\n"
        "\"\"\"\n\n"
        "from app.data.database import get_collection\n\n\n"
        "def init_indexes():\n"
        "    collection = get_collection(\"" + spec.entity_plural + "\")\n"
        "    # No additional indexes are defined yet -- see the module docstring.\n"
        "    return collection\n\n\n"
        "if __name__ == \"__main__\":\n"
        "    init_indexes()\n"
    )
    return [{"path": "app/data/init_indexes.py", "content": content}]
