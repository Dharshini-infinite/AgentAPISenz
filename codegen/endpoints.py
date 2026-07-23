"""Parses the envelope's `endpoints` list (e.g. "GET /invoices/{id}") into a
canonical set of CRUD operations to expose. If no endpoints are given, all
five operations are generated (matches the previous, always-full-CRUD
behavior).
"""

OPERATIONS = ("list", "get_one", "create", "update", "delete")
DEFAULT_OPERATIONS = set(OPERATIONS)


def parse_endpoints(endpoints_raw) -> set:
    if not endpoints_raw:
        return set(DEFAULT_OPERATIONS)

    operations = set()
    for entry in endpoints_raw:
        parts = str(entry).strip().split(None, 1)
        if len(parts) != 2:
            continue
        method, path = parts[0].upper(), parts[1]
        has_id_param = "{" in path

        if method == "GET":
            operations.add("get_one" if has_id_param else "list")
        elif method == "POST":
            operations.add("create")
        elif method in ("PUT", "PATCH"):
            operations.add("update")
        elif method == "DELETE":
            operations.add("delete")

    return operations or set(DEFAULT_OPERATIONS)
