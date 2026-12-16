"""Strict JSON-line protocol client for the local Blender add-on."""
from __future__ import annotations
import json
import socket
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9876
ALLOWED_OPERATIONS = {
    "ping", "scene_summary", "create_primitive", "set_transform",
    "set_render_settings", "render_preview", "save_project", "export_glb",
}

class BlenderBridgeError(RuntimeError):
    """Raised when Blender is unavailable or rejects a request."""

def validate_request(operation: str, params: dict[str, Any]) -> dict[str, Any]:
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError(f"Unsupported operation: {operation}")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    return {"operation": operation, "params": params}

def request_blender(operation: str, params: dict[str, Any] | None = None,
                    *, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                    timeout: float = 120.0) -> dict[str, Any]:
    payload = validate_request(operation, params or {})
    try:
        with socket.create_connection((host, port), timeout=min(timeout, 10.0)) as sock:
            sock.settimeout(timeout)
            stream = sock.makefile("rwb")
            stream.write((json.dumps(payload) + "\\n").encode("utf-8"))
            stream.flush()
            line = stream.readline()
    except OSError as exc:
        raise BlenderBridgeError(
            f"Cannot reach Blender at {host}:{port}. Enable the Blender add-on first. ({exc})"
        ) from exc
    if not line:
        raise BlenderBridgeError("Blender closed the connection without a response")
    try:
        response = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BlenderBridgeError("Blender returned invalid JSON") from exc
    if not response.get("ok"):
        raise BlenderBridgeError(response.get("error", "Blender operation failed"))
    return response.get("result", {})
