"""Turn probe facts into graded findings. Pure Python, no Blender or Rhino.

A finding is a dict:
    id        stable identifier, e.g. "blend.node_overlap"
    tier      what kind of claim it supports (see TIERS)
    strength  1 weak, 2 moderate, 3 strong, within its tier
    title     one line, Korean
    evidence  list of short strings taken from the file
    caveat    the innocent explanation that produces the same pattern

The tiers are kept apart on purpose. A file cannot tell us "an LLM made this":
it can show that a named tool touched it (direct), that the add-on was loaded
when it was saved (env), that the scene was built by code rather than by hand
(scripted), or that a mesh has the shape of a text/image-to-3D output
(genmesh). Code written by a person and code written by an LLM leave the same
marks, so "scripted" never upgrades itself to "LLM".
"""

import json
import os
import re

import redact

TIERS = ("session", "direct", "env", "writer", "scripted", "genmesh", "style", "context", "warning")

HERE = os.path.dirname(os.path.abspath(__file__))

BLENDER_DEFAULT_NAME = re.compile(
    r"^(Cube|Sphere|Icosphere|Cylinder|Cone|Torus|Plane|Circle|Grid|Suzanne|Empty|Camera|Light|"
    r"Point|Sun|Spot|Area|Text|BezierCurve|BezierCircle|NurbsCurve|NurbsCircle|NurbsPath|Curve|"
    r"Armature|Lattice|Mball|Surface|SurfPatch|Material|Mesh|Collection|GPencil|Stroke|Volume|"
    r"Speaker|Image|Key|World|Scene|큐브|구체|원기둥|원뿔|평면|카메라|라이트|빈)([ .]\d{1,3})?$"
)
INDEXED_NAME = re.compile(r"^(.*?[^\d\s._\-])[ _\-]?(\d{1,4})$")
BLENDER_DUP_SUFFIX = re.compile(r"\.\d{3}$")
FACTORY_OBJECTS = {
    "Camera": (7.3589, -6.9258, 4.9583),
    "Light": (4.0762, 1.0055, 5.9039),
}
CREATION_CALL = re.compile(
    r"bpy\.ops\.mesh\.primitive_|bpy\.ops\.(object|curve|surface)\.\w*_add|"
    r"bpy\.data\.(objects|meshes|materials|curves|lights|cameras|collections)\.new|"
    r"from_pydata|nodes\.new\(|bmesh\.new\(|bmesh\.ops\.create_"
)
ADDON_LIKE = re.compile(r"bl_info\s*=|register_class|bpy\.types\.(Panel|Operator|Menu)\b|rig_id\s*=")
STRING_LITERAL = re.compile(r"""(?:"([^"\\\n]{3,64})"|'([^'\\\n]{3,64})')""")
LLM_NOTE = re.compile(r"(?i)(?<![a-z])(claude|chatgpt|gpt-?\d|openai|gemini|copilot|codex|llm|mcp|ai[- ]generated|generated (by|with))(?![a-z])")


def load_markers(path=None):
    with open(path or os.path.join(HERE, "markers.json"), encoding="utf-8") as handle:
        return json.load(handle)


def finding(fid, tier, strength, title, evidence, caveat=""):
    assert tier in TIERS
    return {"id": fid, "tier": tier, "strength": int(strength), "title": title,
            "evidence": [redact.scrub(str(e))[0] for e in evidence][:12], "caveat": caveat}


def is_round(value, decimals=3):
    """True when a float32-stored value is a clean decimal typed by code."""
    return abs(value - round(value, decimals)) <= 2e-6 * max(1.0, abs(value))


def _short(names, limit=6):
    names = list(names)
    shown = ", ".join(str(n) for n in names[:limit])
    return shown + (" 외 %d개" % (len(names) - limit) if len(names) > limit else "")


# --------------------------------------------------------------------------
# shared detectors
# --------------------------------------------------------------------------

def hidden_secret_findings(facts, prefix):
    """A warning for keys redact.py hid in scripts, notes, names or other text."""
    entries = facts.get("hidden_secrets") or []
    if not entries:
        return []
    return [finding(
        prefix + ".secret_in_text", "warning", 3,
        "스크립트나 글 안에 API 키·비밀번호로 보이는 값이 있다 (%d개, 가려서 표시함)" % sum(e["count"] for e in entries),
        ["%s: %d개" % (e["where"], e["count"]) for e in entries],
        "형태로 찾은 것이라 키가 아닐 수도 있다. 이 보고서에서만 가렸고 원본 파일에는 그대로 있다. 원본을 남에게 주면 키도 같이 나간다.")]

def generator_hits(strings, markers):
    """[(text, tool, ambiguous)] for names/paths that contain a generator's name."""
    hits = []
    compiled = [(re.compile(g["regex"]), g) for g in markers.get("generator_terms", [])]
    for text in strings:
        if not text:
            continue
        for rx, g in compiled:
            if rx.search(text):
                hits.append((text, g["tool"], bool(g.get("ambiguous"))))
                break
    return hits


def name_set_hits(strings, markers):
    """[(tool, [matched names], strength)] when every pattern of a set is present."""
    hits = []
    pool = [s for s in dict.fromkeys(strings) if s]
    for entry in markers.get("name_sets", []):
        matched = []
        for pattern in entry["require"]:
            rx = re.compile(pattern)
            found = next((s for s in pool if rx.search(s)), None)
            if found is None:
                matched = []
                break
            matched.append(found)
        if matched:
            hits.append((entry["tool"], matched, int(entry.get("strength", 2))))
    return hits


def path_hits(strings, markers):
    hits = []
    for text in strings:
        for p in markers.get("path_terms", []):
            if text and p["term"] in text:
                hits.append((text, p["tool"]))
    return hits


def indexed_series(names):
    """Names like Leg_0..Leg_3 or axis0..axis15: {stem: [numbers]} with 3+ members.

    Blender's own duplicate suffix (.001) is excluded: that is what the UI
    produces. A loop in code produces _0, _1, _2.
    """
    groups, shown = {}, {}
    for name in names:
        if not name or BLENDER_DUP_SUFFIX.search(name):
            continue
        m = INDEXED_NAME.match(name)
        if not m or len(m.group(1)) < 2:
            continue
        key = m.group(1).rstrip(" _-").lower()
        groups.setdefault(key, set()).add(int(m.group(2)))
        shown.setdefault(key, name[:m.start(2)])
    out = {}
    for key, nums in groups.items():
        if len(nums) < 3:
            continue
        ordered = sorted(nums)
        # a run, not three unrelated numbers such as part numbers
        if ordered[-1] - ordered[0] <= 2 * len(ordered):
            out[shown[key]] = ordered
    return out


def classify_primitive(mesh):
    """Name of the stock primitive whose topology this mesh still has, or None."""
    v, e, f = mesh.get("verts", 0), mesh.get("edges", 0), mesh.get("faces", 0)
    quad = mesh.get("quad_frac", 0.0)
    rcv = mesh.get("radius_cv", 1.0)
    if (v, e, f) == (8, 12, 6):
        return "cube"
    if (v, e, f) == (4, 4, 1):
        return "plane"
    if (v, e, f) == (507, 1005, 500):
        return "monkey"
    if f == 0 and v >= 3 and e == v and rcv < 1e-3:
        return "circle"
    if (v, e, f) in ((12, 30, 20), (42, 120, 80), (162, 480, 320), (642, 1920, 1280),
                     (2562, 7680, 5120), (10242, 30720, 20480)) and rcv < 1e-3:
        return "icosphere"
    if rcv < 1e-3 and f >= 12:
        for rings in range(3, 513):
            if f % rings == 0:
                seg = f // rings
                if seg >= 3 and v == seg * (rings - 1) + 2 and e == seg * (2 * rings - 1):
                    return "uv_sphere"
    if v >= 6 and v % 2 == 0:
        n = v // 2
        if e == 3 * n and f in (n + 2, n) and quad >= n / (n + 2.0) - 0.01:
            return "cylinder"
    if v >= 8 and (v - 2) % 2 == 0:
        n = (v - 2) // 2
        if n >= 3 and e == 5 * n and f == 3 * n:
            return "cylinder"
    if v >= 4:
        n = v - 1
        if e == 2 * n and f in (n + 1, n) and mesh.get("tri_frac", 0.0) >= n / (n + 1.0) - 0.01:
            return "cone"
    if v >= 9 and v == f and e == 2 * v and quad >= 0.999 and mesh.get("boundary_edge_frac", 0) == 0:
        return "torus"
    if quad >= 0.999 and mesh.get("boundary_edge_frac", 0) > 0 and v >= 9:
        bmin, bmax = mesh.get("bbox_min"), mesh.get("bbox_max")
        if bmin and bmax and min(abs(bmax[i] - bmin[i]) for i in range(3)) < 1e-6:
            for a in range(2, 1025):
                if v % a == 0:
                    b = v // a
                    if b >= 2 and f == (a - 1) * (b - 1) and e == a * (b - 1) + b * (a - 1):
                        return "grid"
    return None


# --------------------------------------------------------------------------
# Blender
# --------------------------------------------------------------------------

def _iter_blend_props(facts):
    """Yield (where, kind, key, value) for every stored property."""
    def emit(where, props):
        for kind in ("custom", "system"):
            for key, value in (props or {}).get(kind, {}).items():
                yield where, kind, key, value

    for sc in facts.get("scenes", []):
        yield from emit("scene '%s'" % sc.get("name"), sc.get("props"))
    for ob in facts.get("objects", []):
        yield from emit("object '%s'" % ob.get("name"), ob.get("props"))
    for group, key in (("materials", "material"), ("images", "image")):
        for block in facts.get(group, []):
            yield from emit("%s '%s'" % (key, block.get("name")), block.get("props"))
    for where, props in (facts.get("other_props") or {}).items():
        yield from emit(where, props)


def unmeasured_meshes(facts):
    """Meshes dense enough for the generator check that blend_probe did not measure.

    Above MAX_FACES_FULL faces the probe stores the counts only, so the check
    cannot fire. detect.py says so in the report instead of staying silent.
    """
    return [m for m in facts.get("meshes", [])
            if m.get("users", 1) > 0 and m.get("faces", 0) >= 5000 and "tri_frac" not in m]


def _script_features(body):
    lines = body.splitlines()
    code = [ln for ln in lines if ln.strip()]
    comments = [ln.strip() for ln in code if ln.strip().startswith("#")]
    step = [c for c in comments if re.match(r"#\s*(\d+[.)]|step\s*\d+|create|add|set ?up|build|clear|delete|position|apply|assign|make|define|helper|main)\b", c, re.I)]
    return {
        "lines": len(lines),
        "comment_ratio": round(len(comments) / max(1, len(code)), 3),
        "step_comments": len(step),
        "clear_scene_opener": bool(re.search(r"select_all\(action=['\"]SELECT['\"]\)[\s\S]{0,200}object\.delete\(|for \w+ in (list\()?bpy\.data\.objects\)?:[\s\S]{0,120}remove\(", body)),
        "docstrings": len(re.findall(r'def \w+\([^)]*\):\s*\n\s+("""|\'\'\')', body)),
        "final_print": bool(re.search(r"print\(\s*f?['\"][^'\"]*(created|complete|done|success|finished|generated|완료|생성)", body, re.I)),
        "emoji_or_check": bool(re.search("[\u2705\u2714\u2728\U0001F300-\U0001FAFF]", body)),
    }


def score_blend(facts, markers):
    out = hidden_secret_findings(facts, "blend")
    objects = facts.get("objects", [])
    meshes = facts.get("meshes", [])
    mesh_by_name = {m["name"]: m for m in meshes}

    # 1. stored properties -------------------------------------------------
    env_keys, asset_hits, suspicious, leaked = {}, {}, [], []
    susp_rx = re.compile(markers["suspicious_prop_keys"]["regex"])
    value_strings = []
    for where, kind, key, value in _iter_blend_props(facts):
        matched = False
        for p in markers.get("property_prefixes", []):
            if key.startswith(p["prefix"]):
                matched = True
                if p["meaning"] == "env":
                    env_keys.setdefault(p["tool"], []).append("%s: %s" % (where, key))
                else:
                    asset_hits.setdefault(p["tool"], set()).add(where)
        if isinstance(value, dict) and value.get("redacted") and not value.get("empty", value.get("length", 0) == 0):
            leaked.append("%s: %s (값 %d자, 표시하지 않음)" % (where, key, value.get("length", 0)))
        if isinstance(value, str):
            value_strings.append(value)
        if not matched and susp_rx.match(key):
            suspicious.append("%s: %s" % (where, key))
    for tool, keys in env_keys.items():
        out.append(finding(
            "blend.mcp_env", "env", 3,
            "저장할 때 MCP 애드온이 켜져 있었다 (%s)" % tool, keys,
            "애드온은 실행될 때마다 장면에 이 속성을 쓴다. 그래서 애드온을 켜 둔 Blender에서 저장한 파일에는 "
            "손으로 만든 파일에도 남는다. 어떤 객체를 LLM이 만들었는지는 이것만으로 알 수 없다."))
    for tool, wheres in asset_hits.items():
        out.append(finding(
            "blend.mcp_asset", "direct", 3,
            "MCP 애드온이 내려받아 넣은 에셋이 있다 (%s)" % tool, sorted(wheres),
            "에셋 자체는 사람이 만든 라이브러리 자료(생성물 아님)다. 이 표식은 MCP 도구 호출로 가져왔다는 뜻이다."))
    if suspicious:
        out.append(finding(
            "blend.generation_keys", "direct", 2,
            "생성 파이프라인이 흔히 쓰는 속성 이름이 있다", suspicious,
            "prompt, seed 같은 이름은 사람이 직접 붙인 사용자 속성일 수도 있다. 값을 열어 확인한다."))
    if leaked:
        out.append(finding(
            "blend.secret_in_file", "warning", 3,
            "API 키로 보이는 값이 파일에 평문으로 들어 있다", leaked,
            "출처 판정과는 별개다. 이 .blend를 남에게 주면 키도 같이 나간다."))

    # 2. names and paths ---------------------------------------------------
    names = [o.get("name") for o in objects] + [m.get("name") for m in meshes]
    names += [m.get("name") for m in facts.get("materials", [])]
    names += facts.get("collections", [])
    image_strings = []
    for img in facts.get("images", []):
        image_strings += [img.get("name"), img.get("filepath")]
    paths = image_strings + facts.get("libraries", []) + [t.get("filepath") for t in facts.get("texts", [])]
    p_hits = path_hits([p for p in paths if p], markers)
    if p_hits:
        out.append(finding(
            "blend.mcp_temp_path", "direct", 3,
            "MCP 애드온의 임시 폴더 경로가 파일에 남아 있다",
            ["%s  ← %s" % (text, tool) for text, tool in p_hits],
            "생성 결과나 내려받은 모델을 애드온이 임시 폴더에서 가져왔다는 뜻이다."))
    g_hits = generator_hits([n for n in names + paths + value_strings if n], markers)
    if g_hits:
        sure = [h for h in g_hits if not h[2]]
        out.append(finding(
            "blend.generator_name", "direct", 2 if sure else 1,
            "3D 생성 서비스 이름이 이름·경로에 들어 있다",
            ["%s  ← %s%s" % (t, tool, " (일반 낱말일 수 있음)" if amb else "") for t, tool, amb in g_hits],
            "이름은 누구나 바꿀 수 있고, 우연히 같은 낱말일 수도 있다. 해당 객체를 직접 본다."))

    for tool, matched, strength in name_set_hits([n for n in names + image_strings if n] + [os.path.basename(facts.get("file") or "")], markers):
        out.append(finding(
            "blend.generator_name_set", "direct", strength,
            "이름 조합이 %s의 출력과 같다" % tool, matched,
            "이 서비스가 내보내는 파일의 고정된 이름들이다. 낱말 자체는 흔해서, 조합이 우연히 맞을 수 있다."))

    # 3. scripts stored in the file ---------------------------------------
    datablock_names = {n for n in names if n and len(n) >= 3 and not BLENDER_DEFAULT_NAME.match(n)}
    for txt in facts.get("texts", []):
        body = redact.scrub(txt.get("body") or "")[0]
        if not body.strip():
            continue
        creates = bool(CREATION_CALL.search(body))
        addon_like = bool(ADDON_LIKE.search(body))
        literals = {a or b for a, b in STRING_LITERAL.findall(body)}
        overlap = sorted(literals & datablock_names)
        feats = _script_features(body)
        excerpt = [ln.rstrip()[:110] for ln in body.splitlines()[:10]]
        if creates and overlap:
            out.append(finding(
                "blend.embedded_script", "scripted", 3,
                "파일 안에 이 장면의 객체를 만드는 스크립트가 들어 있다 (%s)" % txt["name"],
                ["스크립트 속 이름과 일치하는 데이터: %s" % _short(overlap), "%d줄" % feats["lines"]] + excerpt,
                "스크립트를 누가 썼는지는 따로 판단해야 한다 (아래 문체 항목)."))
        elif creates:
            out.append(finding(
                "blend.embedded_script", "scripted", 2,
                "파일 안에 객체를 만드는 Python 스크립트가 들어 있다 (%s)" % txt["name"],
                ["%d줄, 장면의 이름과 일치하는 문자열은 없음" % feats["lines"]] + excerpt,
                "스크립트가 이 장면을 만든 것인지는 확인되지 않았다. 다른 실험용 스크립트일 수 있다."))
        else:
            out.append(finding(
                "blend.text_block", "context", 1,
                "텍스트 블록이 있다 (%s)" % txt["name"],
                ["%d줄%s" % (feats["lines"], ", 애드온/리그 UI 스크립트 형태" if addon_like else ", 객체 생성 코드 없음")],
                ""))
        if creates:
            marks = []
            if feats["clear_scene_opener"]:
                marks.append("장면을 전부 지우고 시작")
            if feats["step_comments"] >= 3:
                marks.append("단계 설명 주석 %d개 (# Create …, # Add …)" % feats["step_comments"])
            if feats["comment_ratio"] >= 0.15:
                marks.append("주석 비율 %.0f%%" % (100 * feats["comment_ratio"]))
            if feats["docstrings"] >= 2:
                marks.append("함수마다 docstring %d개" % feats["docstrings"])
            if feats["final_print"]:
                marks.append("끝에 완료 메시지 print")
            if feats["emoji_or_check"]:
                marks.append("이모지/체크 표시")
            if len(marks) >= 2:
                out.append(finding(
                    "blend.script_style", "style", 1,
                    "스크립트 문체가 LLM 출력에서 흔한 형태다 (%s)" % txt["name"], marks,
                    "꼼꼼한 사람이나 튜토리얼 코드도 같은 문체다. 문체만으로는 판정하지 않는다."))

    # 4. transforms typed as numbers --------------------------------------
    total = rounded = 0
    examples = []
    for ob in objects:
        loc = ob.get("location") or [0, 0, 0]
        default_loc = FACTORY_OBJECTS.get(ob.get("name"))
        if default_loc and all(abs(loc[i] - default_loc[i]) < 1e-3 for i in range(3)):
            continue
        comps = [(v, 3, 0.0) for v in loc]
        comps += [(v, 2, 0.0) for v in ob.get("rotation_deg") or []]
        comps += [(v, 3, 1.0) for v in ob.get("scale") or []]
        ob_round = ob_total = 0
        for value, decimals, default in comps:
            if abs(value - default) < 1e-7:
                continue
            ob_total += 1
            if is_round(value, decimals) if decimals == 3 else abs(value - round(value, 2)) < 2e-3:
                ob_round += 1
        total += ob_total
        rounded += ob_round
        if ob_total and ob_round == ob_total and len(examples) < 4:
            examples.append("%s: 위치 %s, 크기 %s" % (
                ob.get("name"), [round(v, 4) for v in loc], [round(v, 4) for v in ob.get("scale", [])]))
    if total >= 6:
        frac = rounded / total
        if frac >= 0.9:
            out.append(finding(
                "blend.round_transforms", "scripted", 3 if total >= 20 else 2,
                "위치·회전·크기 값이 거의 전부 딱 떨어지는 숫자다 (%d개 중 %d개)" % (total, rounded), examples,
                "마우스로 옮기면 1.2385 같은 값이 남는다. 다만 N 패널에 숫자를 직접 치거나 격자 스냅을 쓰는 사람도 같은 값을 만든다."))
        elif frac >= 0.7:
            out.append(finding(
                "blend.round_transforms", "scripted", 1,
                "위치·회전·크기 값의 대부분이 딱 떨어지는 숫자다 (%d개 중 %d개)" % (total, rounded), examples,
                "손으로 옮긴 객체가 섞여 있다. 스크립트로 만든 뒤 손본 장면이나 숫자를 쳐 넣는 작업 습관과 구분되지 않는다."))
        elif frac <= 0.3:
            out.append(finding(
                "blend.dragged_transforms", "context", 1,
                "위치·회전·크기 값이 대부분 딱 떨어지지 않는 소수다 (%d개 중 %d개만 딱 떨어짐)" % (total, rounded), [],
                "마우스로 옮기면 이렇게 되지만, 난수나 삼각함수를 쓰는 스크립트도 이런 값을 만든다. 사람이 만들었다는 근거로 쓰지 않는다."))

    # 5. stock primitives left as they came -------------------------------
    used_meshes = [m for m in meshes if m.get("users", 1) > 0 and m.get("verts", 0) > 0]
    prim = {}
    for m in used_meshes:
        kind = classify_primitive(m)
        if kind:
            prim.setdefault(kind, []).append(m["name"])
    n_prim = sum(len(v) for v in prim.values())
    if len(used_meshes) >= 3 and n_prim / len(used_meshes) >= 0.7:
        out.append(finding(
            "blend.stock_primitives", "scripted", 2 if (len(used_meshes) >= 6 and n_prim / len(used_meshes) >= 0.8) else 1,
            "메시 %d개 중 %d개가 기본 도형의 점·면 개수 그대로다" % (len(used_meshes), n_prim),
            ["%s: %s" % (k, _short(v, 4)) for k, v in sorted(prim.items())],
            "기본 도형을 늘이고 옮겨 조립하는 것은 LLM 스크립트의 전형이지만, 사람이 형태를 잡는 초벌 작업도 같다."))

    # 6. node trees built by code -----------------------------------------
    overlap_trees = [t for t in facts.get("node_trees", []) if t.get("at_origin", 0) >= 2]
    if overlap_trees:
        strong = len(overlap_trees) >= 2 or any(t.get("at_origin", 0) >= 3 for t in overlap_trees)
        out.append(finding(
            "blend.node_overlap", "scripted", 3 if strong else 2,
            "노드 여러 개가 (0, 0)에 겹쳐 쌓인 노드 트리가 %d개 있다" % len(overlap_trees),
            ["%s '%s': 노드 %d개 중 %d개가 원점에 겹침" % (t["owner"], t["name"], t["nodes"], t.get("at_origin", 0))
             for t in overlap_trees[:8]],
            "nodes.new()로 만들고 위치를 주지 않으면 전부 (0, 0)에 쌓인다. 화면에서 노드를 놓으면 이렇게 되지 않는다. "
            "프레임 안 노드는 세지 않았다 (사람이 만든 파일에서도 겹친다)."))
    tidy = [t for t in facts.get("node_trees", [])
            if t.get("free_nodes", t.get("nodes", 0)) >= 4 and t.get("round_locations", 0) == t.get("free_nodes", t.get("nodes"))
            and t.get("at_origin", 0) < 2 and t.get("owner") in ("material", "world")]
    if tidy:
        out.append(finding(
            "blend.node_round_layout", "style", 1,
            "노드 좌표가 전부 10 단위로 떨어지는 노드 트리가 %d개 있다" % len(tidy),
            ["%s '%s': 노드 %d개" % (t["owner"], t["name"], t["nodes"]) for t in tidy[:6]],
            "코드에서 location = (-300, 0)처럼 준 값이다. 노드 편집기의 격자 스냅을 켠 사람도 같은 값을 만든다."))

    # 7. loop-style names --------------------------------------------------
    series = indexed_series([o.get("name") for o in objects])
    if series:
        big = [s for s, nums in series.items() if len(nums) >= 6]
        out.append(finding(
            "blend.indexed_names", "scripted", 2 if (big or len(series) >= 2) else 1,
            "반복문으로 붙인 듯한 번호 이름이 있다 (%d묶음)" % len(series),
            ["%s%d … %s%d (%d개)" % (s, nums[0], s, nums[-1], len(nums)) for s, nums in list(series.items())[:6]],
            "Blender에서 복제하면 .001이 붙는다. _0, _1, 0, 1처럼 붙는 것은 코드의 f-string 형태다. 사람이 직접 번호를 매겼을 수도 있다."))

    # 8. meshes whose coordinates were typed ------------------------------
    typed = [m for m in used_meshes
             if not classify_primitive(m) and m.get("verts", 0) >= 8 and m.get("coord_round_frac", 0) >= 0.95]
    if typed:
        out.append(finding(
            "blend.typed_vertices", "scripted", 3 if len(typed) >= 3 else 2,
            "꼭짓점 좌표가 전부 딱 떨어지는 메시가 %d개 있다 (기본 도형 아님)" % len(typed),
            ["%s: 점 %d개, 딱 떨어지는 좌표 %.0f%%" % (m["name"], m["verts"], 100 * m["coord_round_frac"]) for m in typed[:6]],
            "from_pydata에 숫자 목록을 넘겨 만든 메시의 형태다. 격자 스냅으로 그린 메시나 mm 단위 CAD를 가져온 것도 같다."))

    # 9. naming habits -----------------------------------------------------
    named = [o.get("name") for o in objects if o.get("name")]
    if len(named) >= 5:
        defaults = [n for n in named if BLENDER_DEFAULT_NAME.match(n)]
        if not defaults:
            out.append(finding(
                "blend.all_named", "style", 1,
                "객체 %d개 전부에 설명하는 이름이 붙어 있다 (기본 이름 0개)" % len(named), [_short(named, 8)],
                "LLM 스크립트는 거의 모든 객체에 이름을 준다. 정리를 잘하는 사람도 그렇다."))

    # 10. meshes shaped like generator output -----------------------------
    ob_by_data = {}
    for ob in objects:
        if ob.get("type") == "MESH" and ob.get("data"):
            ob_by_data.setdefault(ob["data"], []).append(ob)
    image_big = [img for img in facts.get("images", [])
                 if img.get("size") and img["size"][0] >= 1024 and img["size"][0] == img["size"][1]]
    for m in used_meshes:
        if m.get("faces", 0) < 5000:
            continue
        pts, why = 0, []
        if m.get("tri_frac", 0) >= 0.99:
            pts += 1
            why.append("삼각형 %.0f%%" % (100 * m["tri_frac"]))
        if m.get("uv_split_ratio", 0) >= 1.6:
            pts += 1
            why.append("UV가 잘게 쪼개짐 (점 1개당 UV 점 %.2f개)" % m["uv_split_ratio"])
        if m.get("uv_layers", 0) and image_big and len([x for x in m.get("materials", []) if x]) <= 1:
            pts += 1
            why.append("재질 1개에 정사각 텍스처 (%s)" % _short(["%s %dpx" % (i["name"], i["size"][0]) for i in image_big], 2))
        cv = m.get("edge_len_cv")
        if cv is not None and cv < 0.5:
            pts += 1
            why.append("모서리 길이가 고름 (변동계수 %.2f)" % cv)
        owners = ob_by_data.get(m["name"], [])
        bare = all(not o.get("modifiers") and not o.get("vertex_groups") for o in owners) and not m.get("shape_keys")
        if pts >= 3 and bare:
            out.append(finding(
                "blend.generated_mesh_shape", "genmesh", 2 if pts >= 4 else 1,
                "메시 '%s': 텍스트/이미지→3D 생성물과 같은 형태다 (면 %d개)" % (m["name"], m["faces"]), why,
                "사진 측량 스캔, 리메시한 조각(sculpt), 게임에서 뽑은 모델도 같은 형태다. 이 기준값은 실제 생성물로 보정하지 않은 어림값이다."))
        elif cv is not None and cv > 1.5 and m.get("tri_frac", 0) >= 0.99 and not m.get("uv_layers"):
            out.append(finding(
                "blend.cad_tessellation", "context", 1,
                "메시 '%s': CAD에서 내보낸 삼각형 메시 형태다 (면 %d개)" % (m["name"], m["faces"]),
                ["삼각형 100%%, UV 없음, 모서리 길이 변동계수 %.2f (길고 가는 삼각형)" % cv],
                "STL/STEP을 가져온 것이다. CAD 원본을 누가 어떻게 만들었는지는 이 파일로 알 수 없다."))

    # 11. things people do by hand ----------------------------------------
    hand = facts.get("hand_work") or {}
    edited = [m for m in used_meshes
              if not classify_primitive(m) and m.get("verts", 0) >= 8
              and m.get("coord_round_frac", 1) < 0.5 and m.get("faces", 0) < 5000]
    notes = []
    if edited:
        notes.append("기본 도형이 아니고 좌표가 불규칙한 메시 %d개 (%s) — 난수를 쓰는 스크립트도 같다" % (len(edited), _short([m["name"] for m in edited], 4)))
    for key, label in (("armatures", "아마추어"), ("weighted_objects", "웨이트가 있는 객체"), ("shape_key_meshes", "셰이프 키 메시"),
                       ("multires_or_sculpt", "멀티레졸루션"), ("grease_pencil", "그리스 펜슬"), ("actions", "애니메이션 액션")):
        if hand.get(key):
            notes.append("%s %d개" % (label, hand[key]))
    if notes:
        out.append(finding(
            "blend.hand_work", "context", 1, "손 작업에서 나올 수 있는 데이터가 있다", notes,
            "스크립트로도 만들 수 있다. 혼합 작업(스크립트 + 손질)일 가능성을 열어 둔다."))
    return out


# --------------------------------------------------------------------------
# Rhino
# --------------------------------------------------------------------------

RHINO_DEFAULT_LAYER = re.compile(r"^(Default|Layer \d{2}|레이어 \d{2}|기본값)$")
RHINO_ANNOTATION_TYPES = ("AnnotationBase", "Hatch", "TextDot", "LinearDimension", "Leader", "Text", "Centermark",
                          "AngularDimension", "RadialDimension", "OrdinateDimension", "InstanceReference")


def score_3dm(facts, markers):
    out = hidden_secret_findings(facts, "3dm")
    objects = facts.get("objects", [])
    counts = facts.get("counts", {})
    app = facts.get("application", {})
    comments = facts.get("start_section_comments", "")

    # 1. who wrote the file ------------------------------------------------
    app_name = (app.get("name") or "").strip()
    if not app_name and "opennurbs" in comments.lower():
        out.append(finding(
            "3dm.written_by_library", "writer", 2,
            "Rhino가 아니라 openNURBS 라이브러리가 직접 쓴 파일이다",
            ["응용 프로그램 이름 없음", comments.strip()[:160],
             "뷰 %s개, 리비전 %s" % (counts.get("views"), facts.get("revision"))],
            "rhino3dm 같은 코드로 만든 파일이다. 다른 CAD나 변환기도 openNURBS로 3dm을 쓴다. "
            "Rhino MCP로 만든 모델은 Rhino가 저장하므로 여기에 걸리지 않는다."))
    elif app_name:
        out.append(finding(
            "3dm.saved_by_app", "context", 1, "저장한 프로그램: %s" % app_name,
            [(app.get("details") or "")[:120], "리비전 %s, 뷰 %s개" % (facts.get("revision"), counts.get("views"))], ""))

    # 2. user text ---------------------------------------------------------
    known = {k["key"]: k for k in markers.get("rhino_user_string_keys", []) if k.get("meaning") == "direct"}
    env_known = {k["key"]: k for k in markers.get("rhino_user_string_keys", []) if k.get("meaning") == "env"}
    env_hits = {}
    prefix_known = markers.get("rhino_doc_string_prefixes", [])
    susp_rx = re.compile(markers["suspicious_prop_keys"]["regex"])
    key_counts, known_hits, susp_hits, values, leaked = {}, {}, {}, [], {}
    sources = [("문서", facts.get("document_strings") or {})]
    sources += [("레이어 '%s'" % l.get("name"), l.get("user_strings") or {}) for l in facts.get("layers", [])]
    sources += [("객체 '%s'" % (o.get("name") or o.get("type")), o.get("user_strings") or {}) for o in objects]
    for where, strings in sources:
        for key, value in strings.items():
            key_counts[key] = key_counts.get(key, 0) + 1
            if isinstance(value, str):
                values.append(value)
            elif isinstance(value, dict) and value.get("redacted") and value.get("length"):
                leaked.setdefault(key, []).append(where)
                continue
            if key in known:
                known_hits.setdefault(key, []).append(where)
            elif key in env_known:
                env_hits.setdefault(key, []).append(where)
            elif any(key.startswith(p["prefix"]) for p in prefix_known):
                p = next(p for p in prefix_known if key.startswith(p["prefix"]))
                known.setdefault(key, p)
                known_hits.setdefault(key, []).append(where)
            elif susp_rx.match(key):
                susp_hits.setdefault(key, []).append(where)
    if "short_id" not in env_hits:
        # created_at / bbox on their own are ordinary key names; they only mean
        # this MCP server when its short_id sits next to them.
        for key in [k for k in known_hits if k in ("created_at", "bbox")]:
            susp_hits[key] = known_hits.pop(key)
    if known_hits:
        out.append(finding(
            "3dm.mcp_user_text", "direct", 3,
            "Rhino MCP 서버가 쓰는 사용자 텍스트 키가 있다",
            ["%s — %s (%d곳: %s)" % (k, known[k]["tool"], len(w), _short(w, 3)) for k, w in known_hits.items()],
            "이 키는 해당 MCP 서버 코드가 쓰는 이름이다. 같은 이름을 다른 스크립트가 쓸 수는 있다."))
    mcp_layers = [(l.get("name"), m) for l in facts.get("layers", []) for m in markers.get("rhino_layer_names", [])
                  if l.get("name") == m["name"]]
    if env_hits or mcp_layers:
        out.append(finding(
            "3dm.mcp_env", "env", 3, "Rhino MCP 서버가 이 문서에 손댄 흔적이 있다",
            ["사용자 텍스트 %s — %s (%d곳)" % (k, env_known[k]["tool"], len(w)) for k, w in env_hits.items()]
            + ["레이어 '%s' — %s" % (n, m["tool"]) for n, m in mcp_layers],
            "이 서버는 뷰포트를 캡처할 때 문서의 모든 객체에 short_id를 붙이고 주석 레이어를 만든다. 사람이 그린 객체에도 붙으므로, "
            "LLM이 이 문서를 들여다봤다는 뜻이지 그 객체를 만들었다는 뜻은 아니다."))
    mat_hits = [(n, m) for n in facts.get("materials", []) for m in markers.get("rhino_material_names", [])
                if n and re.search(m["regex"], n)]
    if mat_hits:
        out.append(finding(
            "3dm.mcp_material", "direct", 2, "Rhino MCP 서버가 만드는 이름의 재질이 있다",
            ["%s — %s" % (n, m["tool"]) for n, m in mat_hits[:8]],
            "이름 규칙이 일치할 뿐이다. 사람이 같은 이름을 붙였을 수 있다."))
    if susp_hits:
        out.append(finding(
            "3dm.generation_keys", "direct", 2,
            "생성 파이프라인이 흔히 쓰는 사용자 텍스트 키가 있다",
            ["%s (%d곳: %s)" % (k, len(w), _short(w, 3)) for k, w in susp_hits.items()],
            "사람이 직접 붙인 속성일 수도 있다. 값을 열어 확인한다."))
    if leaked:
        out.append(finding(
            "3dm.secret_in_file", "warning", 3, "API 키로 보이는 값이 사용자 텍스트에 평문으로 들어 있다",
            ["%s (%d곳, 값은 표시하지 않음)" % (k, len(w)) for k, w in leaked.items()],
            "출처 판정과는 별개다. 이 파일을 남에게 주면 키도 같이 나간다."))
    if key_counts and not known_hits and not susp_hits and not env_hits:
        out.append(finding(
            "3dm.user_text_present", "context", 1, "사용자 텍스트 키가 있다 (알려진 MCP 키는 아님)",
            ["%s × %d" % kv for kv in sorted(key_counts.items(), key=lambda kv: -kv[1])[:10]],
            "Grasshopper, BIM 플러그인, 사람이 붙인 속성 모두 사용자 텍스트를 쓴다."))

    # 3. names, notes ------------------------------------------------------
    names = [o.get("name") for o in objects if o.get("name")]
    layer_names = [l.get("name") for l in facts.get("layers", []) if l.get("name")]
    notes = facts.get("notes") or ""
    for tool, matched, strength in name_set_hits(names + layer_names + [os.path.basename(facts.get("file") or "")], markers):
        out.append(finding(
            "3dm.generator_name_set", "direct", strength, "이름 조합이 %s의 출력과 같다" % tool, matched,
            "낱말 자체는 흔해서, 조합이 우연히 맞을 수 있다."))
    g_hits = generator_hits(names + layer_names + values + ([notes] if notes else []), markers)
    if g_hits:
        sure = [h for h in g_hits if not h[2]]
        out.append(finding(
            "3dm.generator_name", "direct", 2 if sure else 1,
            "3D 생성 서비스 이름이 이름·메모에 들어 있다",
            ["%s  ← %s%s" % (t[:80], tool, " (일반 낱말일 수 있음)" if amb else "") for t, tool, amb in g_hits],
            "이름은 누구나 바꿀 수 있고, 우연히 같은 낱말일 수도 있다."))
    if notes and LLM_NOTE.search(notes):
        out.append(finding(
            "3dm.notes_mention", "direct", 2, "문서 메모에 LLM·MCP를 가리키는 말이 있다",
            [notes.strip()[:240]], "메모는 사람이 쓴 설명일 수 있다. 문맥을 읽는다."))

    series = indexed_series(names)
    if series:
        big = [s for s, nums in series.items() if len(nums) >= 6]
        out.append(finding(
            "3dm.indexed_names", "scripted", 2 if (big or len(series) >= 2) else 1,
            "반복문으로 붙인 듯한 번호 이름이 있다 (%d묶음)" % len(series),
            ["%s%d … %s%d (%d개)" % (s, nums[0], s, nums[-1], len(nums)) for s, nums in list(series.items())[:6]],
            "사람이 직접 번호를 매겼을 수도 있다."))
    if len(objects) >= 5:
        frac = len(names) / len(objects)
        if frac >= 0.8:
            out.append(finding(
                "3dm.all_named", "scripted", 1,
                "객체 %d개 중 %d개에 이름이 붙어 있다" % (len(objects), len(names)), [_short(names, 8)],
                "Rhino에서 손으로 그리면 객체 이름은 대개 비어 있다. 스크립트·MCP는 만들 때 이름을 준다. BIM 플러그인이나 꼼꼼한 사람도 이름을 준다."))
        elif frac <= 0.1:
            out.append(finding(
                "3dm.unnamed", "context", 1, "객체 이름이 거의 비어 있다 (%d개 중 %d개만 이름 있음)" % (len(objects), len(names)), [],
                "손 작업에서 흔하다. 이름을 주지 않는 스크립트도 있다."))

    # 4. one-shot file -----------------------------------------------------
    if app_name and facts.get("revision") is not None and facts["revision"] <= 1 and len(objects) >= 8 \
            and facts.get("created") and facts.get("created") == facts.get("last_edited"):
        out.append(finding(
            "3dm.single_save", "scripted", 1,
            "객체 %d개가 든 파일이 단 한 번 저장되었다 (리비전 %s, 만든 시각 = 마지막 수정 시각)" % (len(objects), facts["revision"]), [],
            "다른 파일에서 '다른 이름으로 저장'이나 내보내기를 해도 이렇게 된다."))

    # 5. coordinates -------------------------------------------------------
    total = rounded = 0
    for o in objects:
        for v in (o.get("bbox") or []) + (o.get("point") or []):
            if abs(v) < 1e-12:
                continue
            total += 1
            rounded += 1 if abs(v - round(v, 3)) <= 1e-9 * max(1.0, abs(v)) else 0
    if total >= 12 and rounded / total >= 0.95:
        out.append(finding(
            "3dm.round_coordinates", "style", 1,
            "객체 경계 좌표가 전부 딱 떨어지는 숫자다 (%d개 중 %d개)" % (total, rounded), [],
            "CAD에서는 사람도 좌표를 쳐서 그리므로 약한 정황일 뿐이다."))

    # 6. meshes ------------------------------------------------------------
    for o in objects:
        m = o.get("mesh")
        if not m or m.get("faces", 0) < 5000:
            continue
        pts, why = 0, []
        if m.get("tri_frac", 0) >= 0.99:
            pts += 1
            why.append("삼각형 %.0f%%" % (100 * m["tri_frac"]))
        if m.get("texture_coords"):
            pts += 1
            why.append("텍스처 좌표 있음")
        cv = m.get("edge_len_cv")
        if cv is not None and cv < 0.5:
            pts += 1
            why.append("모서리 길이가 고름 (변동계수 %.2f)" % cv)
        if pts >= 3:
            out.append(finding(
                "3dm.generated_mesh_shape", "genmesh", 1,
                "메시 '%s': 텍스트/이미지→3D 생성물과 같은 형태다 (면 %d개)" % (o.get("name") or "(이름 없음)", m["faces"]), why,
                "NURBS 모델러인 Rhino에 이런 메시가 있으면 밖에서 가져온 것이다. 스캔 데이터도 같은 형태다. 기준값은 보정하지 않은 어림값이다."))

    # 7. things people do by hand -----------------------------------------
    types = facts.get("object_types") or {}
    hand = []
    ann = sum(n for t, n in types.items() if t in RHINO_ANNOTATION_TYPES)
    if ann:
        hand.append("치수·주석·해치·블록 %d개" % ann)
    for key, label in (("named_views", "저장한 뷰"), ("groups", "그룹"), ("instance_definitions", "블록 정의")):
        if counts.get(key):
            hand.append("%s %d개" % (label, counts[key]))
    # rhino3dm adds "Default" by itself, so it only means something in a file Rhino saved
    default_layers = [n for n in layer_names if RHINO_DEFAULT_LAYER.match(n)] if app_name else []
    if default_layers:
        hand.append("템플릿 기본 레이어 %d개 (%s)" % (len(default_layers), _short(default_layers, 3)))
    if hand:
        out.append(finding(
            "3dm.hand_work", "context", 1, "손 작업에서 주로 나오는 데이터가 있다", hand,
            "스크립트로도 만들 수 있다. 템플릿에서 시작한 파일이면 기본 레이어는 MCP 작업에도 남는다."))
    return out


# --------------------------------------------------------------------------
# glTF / GLB
# --------------------------------------------------------------------------

def score_glb(facts, markers):
    out = hidden_secret_findings(facts, "glb")
    asset = facts.get("asset") or {}
    generator = asset.get("generator") or ""
    strings = [generator, asset.get("copyright") or ""] + facts.get("names", []) + facts.get("extras_strings", [])
    g_hits = generator_hits([s for s in strings if s], markers)
    if g_hits:
        in_generator = any(h[0] == generator for h in g_hits)
        sure = [h for h in g_hits if not h[2]]
        out.append(finding(
            "glb.generator_name", "direct", 3 if (in_generator and sure) else (2 if sure else 1),
            "3D 생성 서비스 이름이 파일 메타데이터·이름에 들어 있다",
            ["%s  ← %s%s" % (t[:90], tool, " (일반 낱말일 수 있음)" if amb else "") for t, tool, amb in g_hits[:10]],
            "asset.generator는 파일을 쓴 프로그램이 적는 값이다. 다른 프로그램에서 다시 내보내면 사라진다."))
    for tool, matched, strength in name_set_hits(facts.get("names", []) + [os.path.basename(facts.get("file") or "")], markers):
        out.append(finding(
            "glb.generator_name_set", "direct", strength, "이름 조합이 %s의 출력과 같다" % tool, matched,
            "이 서비스가 내보내는 파일의 고정된 이름들이다. 낱말 자체는 흔해서, 조합이 우연히 맞을 수 있다."))
    lib = next((w for w in markers.get("gltf_library_writers", []) if w["contains"] in generator), None)
    if lib:
        out.append(finding(
            "glb.written_by_library", "writer", 2, "Python 라이브러리가 쓴 파일이다 (%s)" % lib["label"],
            [generator, lib["note"]],
            "3D 프로그램에서 사람이 내보낸 파일이 아니라 코드가 쓴 파일이다. 생성 서비스의 공개 코드가 이 라이브러리로 쓰지만, 변환 스크립트도 쓴다."))
    out.append(finding(
        "glb.writer", "context", 1, "파일을 쓴 프로그램 (asset.generator): %s" % (generator or "(비어 있음)"),
        ["메시 %d개, 삼각형 약 %d개, 재질 %d개, 이미지 %d개" % (
            facts.get("mesh_count", 0), facts.get("triangles", 0), facts.get("material_count", 0), facts.get("image_count", 0))],
        "Blender에서 내보낸 파일은 'Khronos glTF Blender I/O'로 적힌다. 그 경우 원래 출처는 .blend 쪽을 봐야 한다."))
    if facts.get("triangles", 0) >= 5000 and facts.get("mesh_count", 0) <= 2 and facts.get("image_count", 0) >= 1 \
            and facts.get("material_count", 0) <= 2 and not g_hits:
        out.append(finding(
            "glb.generated_mesh_shape", "genmesh", 1,
            "메시 하나에 텍스처 한 벌인 조밀한 삼각형 모델이다",
            ["삼각형 약 %d개, 메시 %d개, 이미지 %d개" % (facts["triangles"], facts["mesh_count"], facts["image_count"])],
            "생성 서비스의 출력 형태이지만 스캔, 게임 에셋도 같다. 매우 약한 정황이다."))
    return out


# --------------------------------------------------------------------------
# raw byte scan (no Blender / no rhino3dm)
# --------------------------------------------------------------------------

def score_raw(raw, markers, probe_ran):
    out = []
    labels = {m["bytes"]: m for m in markers.get("raw_byte_markers", [])}
    for term, count in (raw.get("marker_counts") or {}).items():
        if not count:
            continue
        info = labels.get(term, {"label": term, "meaning": "direct"})
        if probe_ran and info["meaning"] in ("env", "mcp_asset", "script"):
            continue  # the probe reports these with names attached
        tier = {"env": "env", "script": "scripted", "mcp_asset": "direct"}.get(info["meaning"], "direct")
        out.append(finding(
            "raw.%s" % term.strip("_ ").replace(" ", "_"), tier, 2,
            "파일 바이트 안에 '%s' 문자열이 있다 (%s)" % (term, info["label"]), ["%d번" % count],
            "문자열 검색일 뿐이라 어느 데이터에 붙어 있는지는 모른다. Blender/rhino3dm으로 다시 돌려 확인한다."))
    if raw.get("generator_strings") and not probe_ran:
        out.append(finding(
            "raw.generator_name", "direct", 1, "파일 바이트 안에 3D 생성 서비스 이름이 있다",
            raw["generator_strings"][:8], "짧은 낱말은 우연히 일치할 수 있다."))
    return out


# --------------------------------------------------------------------------
# verdict
# --------------------------------------------------------------------------

LIMITS = [
    "스크립트로 만들었다는 것과 LLM이 만들었다는 것은 다르다. 사람이 쓴 코드와 LLM이 쓴 코드는 파일에 같은 흔적을 남긴다.",
    "흔적이 없다는 것은 사람이 만들었다는 뜻이 아니다. 변환 적용, 이름 바꾸기, 합치기, 새 파일로 붙여 넣기만 해도 대부분 지워진다.",
    "확률(몇 % AI)은 내지 않는다. 그 숫자를 보정할 자료가 없다.",
]


def verdict(findings, complete=True):
    """complete=False: the real probe did not run, so silence means nothing."""
    by = {t: [f for f in findings if f["tier"] == t] for t in TIERS}
    direct = max([f["strength"] for f in by["direct"]], default=0)
    scripted_pts = sum(f["strength"] for f in by["scripted"]) + (1 if by["style"] else 0)
    if not by["scripted"]:
        scripted_pts = 0  # style alone never counts
    genmesh = max([f["strength"] for f in by["genmesh"]], default=0)
    session = max([f["strength"] for f in by["session"]], default=0)
    lines = []
    if session >= 2:
        lines.append("세션 기록과 연결됨: 파일 저장 직전에 이 컴퓨터의 LLM 세션이 같은 이름이 든 코드를 썼다. 기록에서 저장 명령을 확인하면 확정된다.")
    elif session == 1:
        lines.append("세션 기록 후보: 예전 세션에 같은 이름이 있다. 이전 버전의 작업일 수 있어 이 파일을 만든 근거로 쓰지 않는다.")
    if direct >= 2:
        lines.append("직접 흔적 있음: 도구나 생성기의 이름·표식이 파일 안에 남아 있다.")
    elif direct == 1:
        lines.append("직접 흔적 후보: 이름만 일치한다. 해당 객체를 열어 확인해야 한다.")
    if by["env"]:
        lines.append("MCP 환경 흔적: 저장 당시 MCP 애드온이 켜져 있었다. 내용을 LLM이 만들었다는 증거는 아니다.")
    if by["writer"]:
        lines.append("저장 방식: 3D 프로그램이 아니라 코드 라이브러리가 쓴 파일이다. 형상을 어떻게 만들었는지는 별개다.")
    if scripted_pts >= 5:
        lines.append("스크립트 생성 정황 강함: 서로 다른 흔적 여러 개가 코드로 만든 장면을 가리킨다.")
    elif scripted_pts >= 3:
        lines.append("스크립트 생성 정황 보통: 코드로 만든 장면에서 나오는 흔적이 있다.")
    elif scripted_pts >= 1:
        lines.append("스크립트 생성 정황 약함: 한두 가지 흔적뿐이라 손 작업으로도 설명된다.")
    if genmesh >= 2:
        lines.append("생성형 메시 정황: 텍스트/이미지→3D 생성물과 같은 형태의 메시가 있다 (스캔과 구분 안 됨).")
    elif genmesh == 1:
        lines.append("생성형 메시 정황 약함: 형태가 비슷한 메시가 있다 (스캔·리메시와 구분 안 됨).")
    if not complete:
        lines.append("판단 보류: 본 검사(객체·노드·메시)를 하지 못했다. 바이트 검색에서 안 나왔다고 흔적이 없는 것이 아니다.")
    elif not lines:
        lines.append("흔적을 찾지 못함: 이 검사 항목에서는 걸린 것이 없다.")
    return {
        "headline": lines,
        "session": session, "direct": direct, "env": bool(by["env"]), "scripted_points": scripted_pts, "genmesh": genmesh,
        "complete": complete,
        "warnings": [f["title"] for f in by["warning"]],
        "limits": LIMITS,
    }
