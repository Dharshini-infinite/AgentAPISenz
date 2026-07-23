"""Normalizes an incoming request body — either the new Foundry envelope
(`tenant_id` / `step_inputs` / `prior_outputs` / `workspace_path`) or the
legacy flat body — into a single GenerationSpec that every generator
consumes. This is the only place that reads the raw request dict; nothing
downstream needs to know which shape the caller sent.

Free-text `user_request` fields (top-level or step_inputs) are treated as
descriptive context only (used for README text) and are never parsed for
structural directives — the structured step_inputs fields (entity, fields,
database, language, endpoints) are the sole source of truth for what gets
generated.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from .db_registry import resolve_database
from .endpoints import parse_endpoints
from .field_types import normalize_field_type

DOTNET_FRAMEWORK_ALIASES = {"dotnet", ".net", "aspnetcore", "asp.net core", "asp.net", "csharp", "c#"}
PYTHON_FRAMEWORK_ALIASES = {"python", "fastapi", "flask", "django"}

# step_inputs.user_request is usually a short per-call description, but if a
# caller omits it, we fall back to the top-level envelope user_request --
# which can be a long chain-orchestration narrative (cost ceilings, other
# agents' names, internal rationale). That's fine as internal context, but
# it shouldn't be embedded verbatim into a generated project's README.md.
DESCRIPTION_MAX_LENGTH = 300


class SpecValidationError(ValueError):
    pass


@dataclass
class FieldSpec:
    name: str
    type: str
    required: bool = False


@dataclass
class GenerationSpec:
    tenant_id: str
    entity_class: str
    entity_lower: str
    entity_plural: str
    fields: List[FieldSpec]
    language: str
    framework: str
    database: str
    operations: Set[str]
    include_tests: bool
    description: str
    workspace_path: Optional[str]
    prior_outputs: Dict = field(default_factory=dict)


def to_pascal_case(name: str) -> str:
    # Strip anything but letters/digits/underscore first -- this name ends up
    # embedded directly in generated file paths (app/models/{entity_lower}.py,
    # Models/{Entity}.cs, ...), which are later written to workspace_path on
    # disk, so unsanitized input here would be a path-traversal vector.
    safe_name = re.sub(r"[^A-Za-z0-9_]", "", str(name or ""))
    return (safe_name[:1].upper() + safe_name[1:]) if safe_name else "Item"


def resolve_language(language_value, framework_value) -> str:
    language = str(language_value or "").strip().lower()
    if language in DOTNET_FRAMEWORK_ALIASES:
        return "dotnet"
    if language in PYTHON_FRAMEWORK_ALIASES:
        return "python"

    framework = str(framework_value or "").strip().lower()
    if framework in DOTNET_FRAMEWORK_ALIASES:
        return "dotnet"
    return "python"


def _normalize_fields(fields_raw) -> List[FieldSpec]:
    fields_out = []
    seen_names = set()

    for entry in (fields_raw or []):
        name = str(entry.get("name", "")).strip()
        if not name or name.lower() in seen_names:
            continue
        seen_names.add(name.lower())
        fields_out.append(FieldSpec(
            name=name,
            type=normalize_field_type(entry.get("type")),
            required=bool(entry.get("required", False)),
        ))

    if "id" not in seen_names:
        fields_out.insert(0, FieldSpec(name="id", type="int", required=True))

    if len(fields_out) == 1:
        # Only "id" ended up in the list (caller sent no usable fields) --
        # fall back to the old single-"name"-column default shape.
        fields_out.append(FieldSpec(name="name", type="string", required=False))

    return fields_out


def normalize_request(raw_body: dict) -> GenerationSpec:
    step_inputs = raw_body.get("step_inputs")
    is_enveloped = isinstance(step_inputs, dict)
    source = step_inputs if is_enveloped else raw_body

    entity_name = source.get("entity") or source.get("entity_name")
    legacy_user_request = raw_body.get("user_request")
    description = source.get("user_request") or legacy_user_request or ""
    if len(description) > DESCRIPTION_MAX_LENGTH:
        description = description[:DESCRIPTION_MAX_LENGTH].rstrip() + "..."

    if not is_enveloped and not legacy_user_request:
        raise SpecValidationError("user_request field is required")
    if not entity_name and not description:
        raise SpecValidationError("entity (or entity_name) is required")

    entity_class = to_pascal_case(entity_name or "Item")
    entity_lower = entity_class.lower()
    entity_plural = entity_lower + "s"

    language = resolve_language(source.get("language"), source.get("framework"))
    framework = source.get("framework") or ("aspnetcore" if language == "dotnet" else "fastapi")
    database = resolve_database(source.get("database"))
    operations = parse_endpoints(source.get("endpoints"))
    fields = _normalize_fields(source.get("fields"))
    include_tests = bool(source.get("include_tests", True))

    return GenerationSpec(
        tenant_id=raw_body.get("tenant_id", ""),
        entity_class=entity_class,
        entity_lower=entity_lower,
        entity_plural=entity_plural,
        fields=fields,
        language=language,
        framework=framework,
        database=database,
        operations=operations,
        include_tests=include_tests,
        description=description,
        workspace_path=raw_body.get("workspace_path"),
        prior_outputs=raw_body.get("prior_outputs") or {},
    )
