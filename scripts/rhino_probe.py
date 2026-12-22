"""Collect provenance facts from a Rhino .3dm file, without Rhino.

Needs the `rhino3dm` package (McNeel's openNURBS bindings):  pip install rhino3dm

    python rhino_probe.py FILE.3dm --out facts.json

Read-only. The output is a plain JSON "facts" file with no judgement in it;
detect.py turns facts into findings. Every rhino3dm call is wrapped, because
the binding's surface differs between versions and a file can hold object
types an older binding cannot read.
"""

import json
import math
import re
import sys
import time

import redact

SECRET_KEY_RE = re.compile(r"(key|secret|token|passw|credential|auth)", re.I)
MAX_OBJECTS_DETAIL = 20000
MAX_MESH_FACES_SAMPLE = 20000


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _count(table):
    return _try(lambda: len(table), None)


def _safe_pairs(pairs):
    out = {}
    for pair in pairs or []:
        try:
            key, value = pair[0], pair[1]
        except Exception:
            continue
        key = str(key)
        value = "" if value is None else str(value)
        if SECRET_KEY_RE.search(key):
            out[key] = {"redacted": True, "length": len(value)}
        else:
            out[key] = value[:200]
    return out


def _bbox(geometry):
    box = _try(lambda: geometry.GetBoundingBox(True)) or _try(lambda: geometry.GetBoundingBox(False))
    if box is None:
        return None
    try:
        vals = [box.Min.X, box.Min.Y, box.Min.Z, box.Max.X, box.Max.Y, box.Max.Z]
    except Exception:
        return None
    if any(math.isnan(v) or math.isinf(v) or abs(v) > 1e30 for v in vals):
        return None
    return [float(v) for v in vals]


def _mesh_facts(mesh):
    nv = _count(mesh.Vertices) or 0
    nf = _count(mesh.Faces) or 0
    facts = {
        "verts": nv, "faces": nf,
        "texture_coords": _count(mesh.TextureCoordinates) or 0,
        "vertex_colors": _count(mesh.VertexColors) or 0,
    }
    if not nf:
        return facts
    step = max(1, nf // MAX_MESH_FACES_SAMPLE)
    tris = quads = 0
    lengths = []
    for index in range(0, nf, step):
        face = _try(lambda: mesh.Faces[index])
        if face is None:
            continue
        a, b, c, d = face[0], face[1], face[2], face[3]
        corners = [a, b, c] if c == d else [a, b, c, d]
        if c == d:
            tris += 1
        else:
            quads += 1
        pts = []
        for vi in corners:
            p = _try(lambda: mesh.Vertices[vi])
            if p is None:
                pts = []
                break
            pts.append((p.X, p.Y, p.Z))
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            lengths.append(math.dist(p, q))
    seen = tris + quads
    if seen:
        facts["tri_frac"] = round(tris / seen, 4)
    if lengths:
        mean = sum(lengths) / len(lengths)
        if mean > 0:
            var = sum((x - mean) ** 2 for x in lengths) / len(lengths)
            facts["edge_len_cv"] = round(math.sqrt(var) / mean, 4)
    return facts


def collect(path):
    import rhino3dm as r

    t0 = time.time()
    model = r.File3dm.Read(path)
    if model is None:
        raise RuntimeError("rhino3dm could not read %s" % path)

    notes_obj = _try(lambda: model.Notes)
    notes = _try(lambda: notes_obj.Notes) if notes_obj is not None and not isinstance(notes_obj, str) else notes_obj
    facts = {
        "kind": "3dm",
        "probe": "rhino_probe 1",
        "file": path,
        "rhino3dm": _try(lambda: r.__version__),
        "archive_version": _try(lambda: model.ArchiveVersion),
        "application": {
            "name": _try(lambda: model.ApplicationName, ""),
            "details": _try(lambda: model.ApplicationDetails, ""),
            "url": _try(lambda: model.ApplicationUrl, ""),
        },
        "start_section_comments": (_try(lambda: model.StartSectionComments, "") or "")[:600],
        "created": str(_try(lambda: model.Created, "")),
        "created_by_present": bool(_try(lambda: model.CreatedBy, "")),
        "last_edited": str(_try(lambda: model.LastEdited, "")),
        "last_edited_by_present": bool(_try(lambda: model.LastEditedBy, "")),
        "revision": _try(lambda: model.Revision),
        "notes": (notes or "")[:4000] if isinstance(notes, str) else "",
        "units": str(_try(lambda: model.Settings.ModelUnitSystem, "")).replace("UnitSystem.", ""),
        "abs_tolerance": _try(lambda: model.Settings.ModelAbsoluteTolerance),
        "counts": {
            "objects": _count(model.Objects),
            "layers": _count(model.Layers),
            "views": _count(model.Views),
            "named_views": _count(model.NamedViews),
            "materials": _count(model.Materials),
            "instance_definitions": _count(model.InstanceDefinitions),
            "dim_styles": _count(model.DimStyles),
            "groups": _try(lambda: len(model.AllGroups)),
            "plugin_data": _count(model.PlugInData),
            "rdk_xml_chars": _try(lambda: len(model.RdkXml() or "")),
        },
    }

    doc_strings = []
    table = _try(lambda: model.Strings)
    for i in range(_try(lambda: table.Count, 0) or 0):
        key = _try(lambda: table.GetKey(i))
        value = _try(lambda: table.GetValue(i))
        if key is not None:
            doc_strings.append((key, value))
    facts["document_strings"] = _safe_pairs(doc_strings)

    facts["layers"] = []
    for layer in model.Layers:
        facts["layers"].append({
            "name": _try(lambda: layer.Name, ""),
            "path": _try(lambda: layer.FullPath, ""),
            "user_strings": _safe_pairs(_try(lambda: layer.GetUserStrings(), [])),
        })

    facts["materials"] = [(_try(lambda: mat.Name, "") or "") for mat in (_try(lambda: list(model.Materials), []) or [])]

    objects = []
    type_counts = {}
    for index, obj in enumerate(model.Objects):
        geometry = _try(lambda: obj.Geometry)
        attrs = _try(lambda: obj.Attributes)
        type_name = type(geometry).__name__ if geometry is not None else "Unreadable"
        type_counts[type_name] = type_counts.get(type_name, 0) + 1
        if index >= MAX_OBJECTS_DETAIL:
            continue
        entry = {
            "type": type_name,
            "name": (_try(lambda: attrs.Name, "") or "") if attrs is not None else "",
            "layer": _try(lambda: attrs.LayerIndex) if attrs is not None else None,
            "groups": _try(lambda: attrs.GroupCount, 0) if attrs is not None else 0,
            "url_present": bool(_try(lambda: attrs.Url, "")) if attrs is not None else False,
        }
        strings = {}
        if attrs is not None:
            strings.update(_safe_pairs(_try(lambda: attrs.GetUserStrings(), [])))
        if geometry is not None:
            strings.update(_safe_pairs(_try(lambda: geometry.GetUserStrings(), [])))
            entry["bbox"] = _bbox(geometry)
            if type_name == "Mesh":
                entry["mesh"] = _mesh_facts(geometry)
            elif type_name == "Brep":
                entry["brep_faces"] = _count(geometry.Faces)
                entry["solid"] = _try(lambda: bool(geometry.IsSolid))
            elif type_name == "Point":
                loc = _try(lambda: geometry.Location)
                if loc is not None:
                    entry["point"] = [loc.X, loc.Y, loc.Z]
        if strings:
            entry["user_strings"] = strings
        objects.append(entry)
    facts["objects"] = objects
    facts["object_types"] = type_counts
    facts["objects_truncated"] = (facts["counts"]["objects"] or 0) > MAX_OBJECTS_DETAIL
    facts["probe_seconds"] = round(time.time() - t0, 2)
    return redact.scrub_facts(facts)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    path = argv[0]
    facts = collect(path)
    text = json.dumps(facts, ensure_ascii=False)
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("PROBE_WROTE", out)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
