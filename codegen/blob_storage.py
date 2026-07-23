"""Zips generated files and uploads them to the tenant blob container.
Unchanged from the original function_app.py logic -- only relocated. This
upload is unconditional: it always runs, regardless of whether the request
also asked for a workspace_path write.
"""

import io
import logging
import os
import zipfile

from azure.storage.blob import BlobServiceClient, ContentSettings

TENANT_BLOB_CONTAINER = "tenant-sdlcaicoe"


def build_zip_bytes(files: list) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_entry in files:
            zf.writestr(file_entry["path"], file_entry["content"])
    return buffer.getvalue()


def upload_zip_to_blob(files: list, scan_id: str) -> dict:
    connection_string = os.environ.get("TENANT_BLOB_CONNECTION_STRING")
    blob_name = scan_id + ".zip"

    if not connection_string:
        return {"container": TENANT_BLOB_CONTAINER, "blob_name": blob_name, "status": "skipped", "error": "TENANT_BLOB_CONNECTION_STRING is not configured"}

    try:
        blob_service_client = BlobServiceClient.from_connection_string(connection_string)
        container_client = blob_service_client.get_container_client(TENANT_BLOB_CONTAINER)
        blob_client = container_client.get_blob_client(blob_name)
        blob_client.upload_blob(
            build_zip_bytes(files),
            overwrite=True,
            content_settings=ContentSettings(content_type="application/zip")
        )
        return {"container": TENANT_BLOB_CONTAINER, "blob_name": blob_name, "status": "uploaded", "url": blob_client.url}
    except Exception as exc:
        logging.exception("Failed to upload generated project zip to blob storage")
        return {"container": TENANT_BLOB_CONTAINER, "blob_name": blob_name, "status": "failed", "error": str(exc)}
