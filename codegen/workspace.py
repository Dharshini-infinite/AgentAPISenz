"""Writes generated files to the pipeline workspace on disk, when the
envelope provides one, so a chained downstream agent (e.g. a frontend
generator that declares a precondition on `api_files_generated`) can read
them directly instead of having to unzip blob storage. This is additive --
it never replaces the blob upload.
"""

import logging
import os


def write_files_to_workspace(files: list, workspace_path: str) -> dict:
    if not workspace_path:
        return {"status": "skipped", "reason": "no workspace_path provided"}

    try:
        written_paths = []
        for file_entry in files:
            full_path = os.path.join(workspace_path, file_entry["path"])
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(file_entry["content"])
            written_paths.append(full_path)

        return {"status": "written", "workspace_path": workspace_path, "file_count": len(written_paths), "files": written_paths}
    except OSError as exc:
        logging.exception("Failed to write generated project to workspace_path")
        return {"status": "failed", "workspace_path": workspace_path, "error": str(exc)}
