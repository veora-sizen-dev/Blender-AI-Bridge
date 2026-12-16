"""MCP server exposing safe Blender production operations."""
from __future__ import annotations
import os
from typing import Any
from mcp.server.fastmcp import FastMCP
from .protocol import request_blender

mcp = FastMCP("blender-production-bridge")

def _call(operation: str, **params: Any) -> dict[str, Any]:
    return request_blender(
        operation, params,
        host=os.getenv("BLENDER_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.getenv("BLENDER_BRIDGE_PORT", "9876")),
        timeout=float(os.getenv("BLENDER_BRIDGE_TIMEOUT", "120")),
    )

@mcp.tool()
def blender_status() -> dict[str, Any]:
    """Check whether the local Blender add-on is running."""
    return _call("ping")

@mcp.tool()
def get_scene_summary() -> dict[str, Any]:
    """Return scene, frame range, render engine, camera and object inventory."""
    return _call("scene_summary")

@mcp.tool()
def create_primitive(primitive: str, name: str = "",
                     location: list[float] | None = None,
                     scale: list[float] | None = None) -> dict[str, Any]:
    """Create cube, uv_sphere, cylinder, cone, torus or plane."""
    return _call("create_primitive", primitive=primitive, name=name,
                 location=location or [0, 0, 0], scale=scale or [1, 1, 1])

@mcp.tool()
def set_object_transform(name: str, location: list[float] | None = None,
                         rotation_degrees: list[float] | None = None,
                         scale: list[float] | None = None) -> dict[str, Any]:
    """Set an object's location, Euler rotation in degrees and/or scale."""
    return _call("set_transform", name=name, location=location,
                 rotation_degrees=rotation_degrees, scale=scale)

@mcp.tool()
def configure_render(engine: str = "BLENDER_EEVEE_NEXT",
                     resolution_x: int = 1280, resolution_y: int = 720,
                     resolution_percentage: int = 100, frame_start: int = 1,
                     frame_end: int = 120, fps: int = 24) -> dict[str, Any]:
    """Configure render engine, resolution, frame range and frame rate."""
    return _call("set_render_settings", engine=engine, resolution_x=resolution_x,
                 resolution_y=resolution_y, resolution_percentage=resolution_percentage,
                 frame_start=frame_start, frame_end=frame_end, fps=fps)

@mcp.tool()
def render_preview(output_path: str, frame: int = 1) -> dict[str, Any]:
    """Render one frame to an absolute PNG path on the Blender host."""
    return _call("render_preview", output_path=output_path, frame=frame)

@mcp.tool()
def save_blend_file(output_path: str) -> dict[str, Any]:
    """Save the current Blender project to an absolute .blend path."""
    return _call("save_project", output_path=output_path)

@mcp.tool()
def export_scene_glb(output_path: str, selected_only: bool = False) -> dict[str, Any]:
    """Export the scene or selected objects as glTF binary (.glb)."""
    return _call("export_glb", output_path=output_path, selected_only=selected_only)

def main() -> None:
    mcp.run()

if __name__ == "__main__":
    main()
