"""Collect provenance facts from the Blender file that is currently open.

Runs INSIDE Blender. It only reads: nothing in the file is changed or saved.

Headless (what detect.py does):
    blender -b --factory-startup --disable-autoexec FILE.blend \
        --python blend_probe.py -- --out facts.json

Live session (e.g. through a Blender MCP `execute_blender_code` call):
    import runpy
    runpy.run_path("<skill>/scripts/blend_probe.py",
                   init_globals={"PROBE_OUT": "/path/to/facts.json"})

The output is a plain JSON "facts" file. It makes no judgement; detect.py
turns facts into findings. String values of properties whose name looks like
a credential are never written out, only their length. Credentials inside
stored scripts and other text are hidden by redact.py before anything is
printed or saved.
"""

import json
import math
import os
import re
import sys
import time

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import redact
finally:
    sys.path.pop(0)

try:
    import numpy as np
except Exception:  # Blender always bundles numpy, but stay usable without it
    np = None

SECRET_KEY_RE = re.compile(r"(key|secret|token|passw|credential|auth)", re.I)
MAX_TEXT_CHARS = 200_000
MAX_SAMPLE_VERTS = 20_000
MAX_FACES_FULL = 2_000_000
ID_COLLECTIONS = (
    "objects", "meshes", "materials", "images", "collections", "scenes",
    "worlds", "cameras", "lights", "curves", "node_groups", "textures",
    "armatures", "actions",
)


def _safe_value(key, value):
    """A short, non-sensitive description of a property value."""
    if isinstance(value, str):
        if SECRET_KEY_RE.search(key):
            return {"redacted": True, "length": len(value), "empty": len(value) == 0}
        return value[:120]
    if isinstance(value, (bool, int, float)):
        return value
    try:
        seq = list(value)
        if all(isinstance(v, (int, float)) for v in seq[:16]):
            return [round(float(v), 6) for v in seq[:16]]
    except Exception:
        pass
    return "<%s>" % type(value).__name__


def _id_props(block):
    """Custom properties plus, on Blender 5+, add-on defined ("system") ones.

    When the add-on that defined a property is not loaded (factory startup),
    its stored values still sit in the file and show up here by name.
    """
    out = {"custom": {}, "system": {}}
    try:
        for key in block.keys():
            if key in ("_RNA_UI", "cycles", "cycles_visibility"):
                continue
            out["custom"][key] = _safe_value(key, block[key])
    except Exception:
        pass
    getter = getattr(block, "bl_system_properties_get", None)
    if getter is not None:
        try:
            sysprops = getter()
            if sysprops is not None:
                for key in sysprops.keys():
                    if key in ("cycles", "cycles_visibility", "cycles_curves"):
                        continue
                    out["system"][key] = _safe_value(key, sysprops[key])
        except Exception:
            pass
    return out


def _mesh_facts(me):
    nv, ne, nf = len(me.vertices), len(me.edges), len(me.polygons)
    facts = {
        "name": me.name, "users": me.users, "verts": nv, "edges": ne, "faces": nf,
        "uv_layers": len(me.uv_layers),
        "color_attributes": len(getattr(me, "color_attributes", []) or []),
        "shape_keys": len(me.shape_keys.key_blocks) if me.shape_keys else 0,
        "materials": [m.name if m else None for m in me.materials],
    }
    if np is None or nv == 0:
        return facts

    co = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    sample = co if nv <= MAX_SAMPLE_VERTS else co[:: max(1, nv // MAX_SAMPLE_VERTS)]
    s64 = sample.astype(np.float64)
    # A coordinate typed in code (0.25, 1.5) survives float32 as a value that
    # rounds cleanly to 3 decimals; a dragged or sculpted one almost never does.
    is_round = np.abs(s64 - np.round(s64, 3)) <= 2e-6 * np.maximum(1.0, np.abs(s64))
    facts["coord_round_frac"] = round(float(is_round.mean()), 4)
    facts["bbox_min"] = [round(float(v), 5) for v in co.min(axis=0)]
    facts["bbox_max"] = [round(float(v), 5) for v in co.max(axis=0)]
    centroid = s64.mean(axis=0)
    radii = np.linalg.norm(s64 - centroid, axis=1)
    facts["radius_cv"] = round(float(radii.std() / radii.mean()), 5) if radii.mean() > 0 else 0.0

    if nf and nf <= MAX_FACES_FULL:
        loop_total = np.empty(nf, dtype=np.int32)
        me.polygons.foreach_get("loop_total", loop_total)
        facts["tri_frac"] = round(float((loop_total == 3).mean()), 4)
        facts["quad_frac"] = round(float((loop_total == 4).mean()), 4)
        facts["ngon_frac"] = round(float((loop_total > 4).mean()), 4)

        nl = len(me.loops)
        loop_edge = np.empty(nl, dtype=np.int32)
        me.loops.foreach_get("edge_index", loop_edge)
        edge_faces = np.bincount(loop_edge, minlength=ne)
        facts["boundary_edge_frac"] = round(float((edge_faces == 1).mean()), 4) if ne else 0.0
        facts["nonmanifold_edge_frac"] = round(float((edge_faces > 2).mean()), 4) if ne else 0.0
        facts["loose_edge_frac"] = round(float((edge_faces == 0).mean()), 4) if ne else 0.0

        ev = np.empty(ne * 2, dtype=np.int32)
        me.edges.foreach_get("vertices", ev)
        ev = ev.reshape(-1, 2)
        elen = np.linalg.norm(co[ev[:, 0]].astype(np.float64) - co[ev[:, 1]].astype(np.float64), axis=1)
        if elen.size and elen.mean() > 0:
            facts["edge_len_cv"] = round(float(elen.std() / elen.mean()), 4)

        if me.uv_layers and nl:
            uv = np.empty(nl * 2, dtype=np.float32)
            layer = me.uv_layers.active or me.uv_layers[0]
            try:
                layer.uv.foreach_get("vector", uv)
            except Exception:
                layer.data.foreach_get("uv", uv)
            uv = np.round(uv.reshape(-1, 2).astype(np.float64), 5)
            loop_vert = np.empty(nl, dtype=np.int32)
            me.loops.foreach_get("vertex_index", loop_vert)
            keyed = np.column_stack([loop_vert.astype(np.float64), uv])
            uv_verts = np.unique(keyed, axis=0).shape[0]
            # 1.0 = no seams at all; hand unwraps sit a little above 1; automatic
            # atlases cut the surface into many charts and go well above.
            facts["uv_split_ratio"] = round(uv_verts / float(nv), 4)
    return facts


def _node_tree_facts(owner_kind, owner_name, tree):
    nodes = list(tree.nodes)
    # Frames and nodes inside frames are left out of the position checks: a
    # framed node's position can be relative, and copied frames stack exactly.
    free = [n for n in nodes if n.bl_idname != "NodeFrame" and n.parent is None]
    locs = [(round(n.location.x, 3), round(n.location.y, 3)) for n in free]
    seen = {}
    for loc in locs:
        seen[loc] = seen.get(loc, 0) + 1
    overlap = sum(c for c in seen.values() if c > 1)

    def is_round(v):
        return abs(v - round(v)) < 1e-3 and int(round(v)) % 10 == 0

    return {
        "owner": owner_kind, "name": owner_name, "nodes": len(nodes), "free_nodes": len(free),
        "links": len(tree.links),
        "types": sorted({n.bl_idname for n in nodes})[:40],
        "overlapping": overlap,
        "at_origin": sum(1 for loc in locs if loc == (0.0, 0.0)),
        "round_locations": sum(1 for x, y in locs if is_round(x) and is_round(y)),
        "frames": sum(1 for n in nodes if n.bl_idname == "NodeFrame"),
        "image_nodes": sum(1 for n in nodes if n.bl_idname in ("ShaderNodeTexImage", "ShaderNodeTexEnvironment")),
    }


def _object_facts(ob):
    rot = ob.rotation_euler if ob.rotation_mode not in ("QUATERNION", "AXIS_ANGLE") else ob.matrix_basis.to_euler()
    facts = {
        "name": ob.name, "type": ob.type,
        "data": ob.data.name if ob.data is not None else None,
        "parent": ob.parent.name if ob.parent else None,
        "location": [float(v) for v in ob.location],
        "rotation_deg": [math.degrees(float(v)) for v in rot],
        "scale": [float(v) for v in ob.scale],
        "modifiers": [{"type": m.type, "name": m.name} for m in ob.modifiers],
        "constraints": len(ob.constraints),
        "vertex_groups": len(ob.vertex_groups) if hasattr(ob, "vertex_groups") else 0,
        "animated": bool(ob.animation_data and ob.animation_data.action),
        "instance_collection": ob.instance_collection.name if ob.instance_collection else None,
    }
    props = _id_props(ob)
    if props["custom"] or props["system"]:
        facts["props"] = props
    return facts


def collect():
    t0 = time.time()
    data = bpy.data
    facts = {
        "kind": "blend",
        "probe": "blend_probe 1",
        "file": data.filepath,
        "blender_running": bpy.app.version_string,
        "file_saved_with": list(data.version),
        "background": bool(bpy.app.background),
        "counts": {name: len(getattr(data, name)) for name in ID_COLLECTIONS if hasattr(data, name)},
    }
    for extra in ("texts", "libraries", "grease_pencils", "grease_pencils_v3", "fonts", "volumes", "pointclouds"):
        if hasattr(data, extra):
            facts["counts"][extra] = len(getattr(data, extra))

    facts["scenes"] = []
    for sc in data.scenes:
        facts["scenes"].append({
            "name": sc.name, "props": _id_props(sc),
            "unit_system": sc.unit_settings.system,
            "unit_scale": sc.unit_settings.scale_length,
            "frame_range": [sc.frame_start, sc.frame_end],
            "engine": sc.render.engine,
        })

    facts["objects"] = [_object_facts(ob) for ob in data.objects]
    facts["meshes"] = [_mesh_facts(me) for me in data.meshes]

    trees = []
    for mat in data.materials:
        if mat.node_tree:
            trees.append(_node_tree_facts("material", mat.name, mat.node_tree))
    for world in data.worlds:
        if world.node_tree:
            trees.append(_node_tree_facts("world", world.name, world.node_tree))
    for group in data.node_groups:
        trees.append(_node_tree_facts("node_group:" + group.bl_idname, group.name, group))
    facts["node_trees"] = trees

    facts["materials"] = []
    for mat in data.materials:
        entry = {"name": mat.name, "users": mat.users, "use_nodes": bool(mat.node_tree)}
        props = _id_props(mat)
        if props["custom"] or props["system"]:
            entry["props"] = props
        facts["materials"].append(entry)

    facts["images"] = []
    for img in data.images:
        entry = {
            "name": img.name, "source": img.source, "size": list(img.size),
            "filepath": img.filepath, "packed": bool(img.packed_file),
        }
        props = _id_props(img)
        if props["custom"] or props["system"]:
            entry["props"] = props
        facts["images"].append(entry)

    facts["texts"] = []
    for txt in data.texts:
        body = txt.as_string()
        chars = len(body)
        body, hidden = redact.scrub(body)  # before the cut below, so no key is split
        if hidden:
            facts.setdefault("hidden_secrets", []).append({"where": "texts '%s'" % txt.name, "count": hidden})
        facts["texts"].append({
            "name": txt.name, "chars": chars, "lines": body.count("\n") + 1,
            "filepath": txt.filepath, "in_memory": bool(txt.is_in_memory),
            "truncated": len(body) > MAX_TEXT_CHARS,
            "body": body[:MAX_TEXT_CHARS],
        })

    facts["collections"] = [c.name for c in data.collections]
    facts["libraries"] = [lib.filepath for lib in data.libraries]
    facts["other_props"] = {}
    for coll_name in ("collections", "worlds", "meshes", "cameras", "lights", "node_groups"):
        for block in getattr(data, coll_name, []):
            props = _id_props(block)
            if props["custom"] or props["system"]:
                facts["other_props"]["%s/%s" % (coll_name, block.name)] = props

    facts["hand_work"] = {
        "armatures": len(data.armatures),
        "actions": len(data.actions),
        "shape_key_meshes": sum(1 for me in data.meshes if me.shape_keys),
        "multires_or_sculpt": sum(1 for ob in data.objects for m in ob.modifiers if m.type == "MULTIRES"),
        "weighted_objects": sum(1 for ob in data.objects if getattr(ob, "vertex_groups", None) and len(ob.vertex_groups)),
        "grease_pencil": facts["counts"].get("grease_pencils", 0) + facts["counts"].get("grease_pencils_v3", 0),
    }
    facts["probe_seconds"] = round(time.time() - t0, 2)
    return redact.scrub_facts(facts)


def _main():
    out = globals().get("PROBE_OUT")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    facts = collect()
    text = json.dumps(facts, ensure_ascii=False)
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("PROBE_WROTE", out)
    else:
        print("PROBE_JSON_BEGIN")
        print(text)
        print("PROBE_JSON_END")


_main()
