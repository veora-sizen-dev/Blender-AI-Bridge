bl_info = {
    "name": "Blender Production Bridge",
    "author": "veora-sizen-dev",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "View3D > Sidebar > Production Bridge",
    "description": "Local MCP bridge for structured Blender production automation",
    "category": "Interface",
}

import bpy
import json
import math
import os
import queue
import socket
import threading

HOST, PORT = "127.0.0.1", 9876
_requests = queue.Queue()
_stop_event = threading.Event()
_server_thread = None

def _safe_path(path, extension):
    if not isinstance(path, str) or not os.path.isabs(path):
        raise ValueError("Output path must be absolute")
    if not path.lower().endswith(extension):
        raise ValueError("Output path must end with " + extension)
    if not os.path.isdir(os.path.dirname(path)):
        raise ValueError("Output directory does not exist")
    return path

def _execute(operation, p):
    if operation == "ping":
        return {"status": "ok", "blender_version": bpy.app.version_string}

    if operation == "scene_summary":
        scene = bpy.context.scene
        return {
            "scene": scene.name,
            "frame_current": scene.frame_current,
            "frame_start": scene.frame_start,
            "frame_end": scene.frame_end,
            "fps": scene.render.fps,
            "engine": scene.render.engine,
            "active_camera": scene.camera.name if scene.camera else None,
            "object_count": len(scene.objects),
            "objects": [{"name": o.name, "type": o.type} for o in scene.objects],
        }

    if operation == "create_primitive":
        kinds = {
            "cube": bpy.ops.mesh.primitive_cube_add,
            "uv_sphere": bpy.ops.mesh.primitive_uv_sphere_add,
            "cylinder": bpy.ops.mesh.primitive_cylinder_add,
            "cone": bpy.ops.mesh.primitive_cone_add,
            "torus": bpy.ops.mesh.primitive_torus_add,
            "plane": bpy.ops.mesh.primitive_plane_add,
        }
        primitive = str(p.get("primitive", "")).lower()
        if primitive not in kinds:
            raise ValueError("primitive must be cube, uv_sphere, cylinder, cone, torus or plane")
        location, scale = p.get("location", [0, 0, 0]), p.get("scale", [1, 1, 1])
        if len(location) != 3 or len(scale) != 3:
            raise ValueError("location and scale must each contain 3 numbers")
        location = [float(v) for v in location]
        scale = [float(v) for v in scale]
        if any(abs(v) > 100000 for v in location + scale):
            raise ValueError("Transform values exceed safety limits")
        kinds[primitive](location=location)
        obj = bpy.context.object
        if p.get("name"):
            obj.name = str(p["name"])[:128]
        obj.scale = scale
        return {"name": obj.name, "type": obj.type}

    if operation == "set_transform":
        obj = bpy.data.objects.get(p.get("name", ""))
        if obj is None:
            raise ValueError("Object not found: " + str(p.get("name")))
        if p.get("location") is not None:
            if len(p["location"]) != 3:
                raise ValueError("location must contain 3 numbers")
            obj.location = tuple(float(v) for v in p["location"])
        if p.get("rotation_degrees") is not None:
            if len(p["rotation_degrees"]) != 3:
                raise ValueError("rotation_degrees must contain 3 numbers")
            obj.rotation_euler = tuple(math.radians(float(v)) for v in p["rotation_degrees"])
        if p.get("scale") is not None:
            if len(p["scale"]) != 3:
                raise ValueError("scale must contain 3 numbers")
            obj.scale = tuple(float(v) for v in p["scale"])
        return {"name": obj.name, "location": list(obj.location), "scale": list(obj.scale)}

    if operation == "set_render_settings":
        scene = bpy.context.scene
        available = {item.identifier for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
        engine = p.get("engine", "BLENDER_EEVEE_NEXT")
        if engine not in available:
            raise ValueError("Unsupported render engine: " + str(engine))
        rx, ry = int(p.get("resolution_x", 1280)), int(p.get("resolution_y", 720))
        pct = int(p.get("resolution_percentage", 100))
        start, end, fps = int(p.get("frame_start", 1)), int(p.get("frame_end", 120)), int(p.get("fps", 24))
        if not (16 <= rx <= 16384 and 16 <= ry <= 16384 and 1 <= pct <= 100):
            raise ValueError("Invalid render resolution")
        if not (1 <= start <= end <= 100000 and 1 <= fps <= 240):
            raise ValueError("Invalid frame range or fps")
        scene.render.engine = engine
        scene.render.resolution_x, scene.render.resolution_y = rx, ry
        scene.render.resolution_percentage = pct
        scene.frame_start, scene.frame_end, scene.render.fps = start, end, fps
        return {"engine": engine, "resolution": [rx, ry, pct], "frame_range": [start, end], "fps": fps}

    if operation == "render_preview":
        path = _safe_path(p.get("output_path"), ".png")
        scene, frame = bpy.context.scene, int(p.get("frame", 1))
        if not scene.frame_start <= frame <= scene.frame_end:
            raise ValueError("frame is outside the scene frame range")
        old_path, old_format, old_frame = scene.render.filepath, scene.render.image_settings.file_format, scene.frame_current
        try:
            scene.frame_set(frame)
            scene.render.image_settings.file_format = "PNG"
            scene.render.filepath = path
            bpy.ops.render.render(write_still=True)
        finally:
            scene.render.filepath = old_path
            scene.render.image_settings.file_format = old_format
            scene.frame_set(old_frame)
        return {"output_path": path, "frame": frame}

    if operation == "save_project":
        path = _safe_path(p.get("output_path"), ".blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        return {"output_path": path}

    if operation == "export_glb":
        path = _safe_path(p.get("output_path"), ".glb")
        selected = bool(p.get("selected_only", False))
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=selected)
        return {"output_path": path, "selected_only": selected}

    raise ValueError("Unsupported operation: " + str(operation))

def _timer_pump():
    try:
        while True:
            item = _requests.get_nowait()
            try:
                item["response"]["value"] = {"ok": True, "result": _execute(item["operation"], item["params"])}
            except Exception as exc:
                item["response"]["value"] = {"ok": False, "error": str(exc)}
            finally:
                item["event"].set()
    except queue.Empty:
        pass
    return 0.05 if not _stop_event.is_set() else None

def _client_worker(conn):
    try:
        with conn:
            stream = conn.makefile("rwb")
            raw = stream.readline(1024 * 1024)
            if not raw:
                return
            request = json.loads(raw.decode("utf-8"))
            operation, params = request.get("operation"), request.get("params", {})
            allowed = {"ping", "scene_summary", "create_primitive", "set_transform",
                       "set_render_settings", "render_preview", "save_project", "export_glb"}
            if operation not in allowed or not isinstance(params, dict):
                raise ValueError("Invalid operation or params")
            response, event = {"value": None}, threading.Event()
            _requests.put({"operation": operation, "params": params, "response": response, "event": event})
            if not event.wait(timeout=600):
                raise TimeoutError("Blender operation timed out")
            stream.write((json.dumps(response["value"]) + "\n").encode("utf-8"))
            stream.flush()
    except Exception as exc:
        try:
            conn.sendall((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
        except OSError:
            pass

def _server_loop():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.listen(8)
        server.settimeout(0.5)
        while not _stop_event.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            threading.Thread(target=_client_worker, args=(conn,), daemon=True).start()

class BLENDERPRODUCTIONBRIDGE_OT_status(bpy.types.Operator):
    bl_idname = "blender_production_bridge.status"
    bl_label = "Bridge Status"
    def execute(self, context):
        self.report({"INFO"}, "Bridge listening on 127.0.0.1:9876")
        return {"FINISHED"}

class BLENDERPRODUCTIONBRIDGE_PT_panel(bpy.types.Panel):
    bl_label = "Production Bridge"
    bl_idname = "BLENDERPRODUCTIONBRIDGE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Production Bridge"
    def draw(self, context):
        self.layout.label(text="Local MCP: 127.0.0.1:9876")
        self.layout.operator("blender_production_bridge.status", icon="CHECKMARK")

def register():
    global _server_thread
    bpy.utils.register_class(BLENDERPRODUCTIONBRIDGE_OT_status)
    bpy.utils.register_class(BLENDERPRODUCTIONBRIDGE_PT_panel)
    _stop_event.clear()
    if _server_thread is None or not _server_thread.is_alive():
        _server_thread = threading.Thread(target=_server_loop, daemon=True)
        _server_thread.start()
    if not bpy.app.timers.is_registered(_timer_pump):
        bpy.app.timers.register(_timer_pump, first_interval=0.1, persistent=True)

def unregister():
    _stop_event.set()
    if bpy.app.timers.is_registered(_timer_pump):
        bpy.app.timers.unregister(_timer_pump)
    for cls in (BLENDERPRODUCTIONBRIDGE_PT_panel, BLENDERPRODUCTIONBRIDGE_OT_status):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
