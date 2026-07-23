"""Operator-level kill switch for the Alembic/seed-data scaffolding.

The Foundry envelope has no per-request field to opt in or out of this
(there is no step_inputs.include_migrations / step_inputs.seed_data), so
migrations + seed data are generated for every request by default. The only
control is this single environment variable on the Azure Function itself,
for an operator to disable both globally without a code change.
"""

import os

ENV_VAR_NAME = "ENABLE_MIGRATIONS_AND_SEED"
_FALSY_VALUES = {"false", "0", "no", "off"}


def migrations_and_seed_enabled() -> bool:
    raw = os.environ.get(ENV_VAR_NAME, "true")
    return str(raw).strip().lower() not in _FALSY_VALUES
