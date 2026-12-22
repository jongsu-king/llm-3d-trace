"""Tests for llm-3d-trace.

    python3 -m unittest discover -s tests

Rule tests use hand-built facts and need nothing installed. The file tests
build real .blend / .3dm fixtures and are skipped when Blender or rhino3dm is
missing (set BLENDER to point at the executable if it is not found).
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
sys.path.insert(0, SCRIPTS)

import detect  # noqa: E402
import redact  # noqa: E402
import rules  # noqa: E402
import session_link  # noqa: E402

try:
    from compression.zstd import compress as zstd_compress
except ImportError:
    try:
        import zstandard
        zstd_compress = zstandard.ZstdCompressor().compress
    except ImportError:
        zstd_compress = None

MARKERS = rules.load_markers()

# Made up, and put together here so that no scanner mistakes it for a real key.
FAKE = "FAKE0" + "Abc123xyz" * 4


def ids(findings, tier=None):
    return {f["id"] for f in findings if tier is None or f["tier"] == tier}


def blend_facts(**over):
    facts = {"kind": "blend", "file": "x.blend", "scenes": [{"name": "Scene", "props": {"custom": {}, "system": {}}}],
             "objects": [], "meshes": [], "materials": [], "images": [], "texts": [], "collections": [],
             "libraries": [], "node_trees": [], "other_props": {}, "hand_work": {}}
    facts.update(over)
    return facts


def obj(name, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), **extra):
    entry = {"name": name, "type": "MESH", "data": name, "location": list(loc), "rotation_deg": list(rot),
             "scale": list(scale), "modifiers": [], "vertex_groups": 0}
    entry.update(extra)
    return entry


class Helpers(unittest.TestCase):
    def test_is_round_tolerates_float32(self):
        import array
        stored = array.array("f", [0.1, 1.25, 3.8])  # what Blender keeps
        self.assertTrue(all(rules.is_round(v) for v in stored))
        self.assertFalse(rules.is_round(1.2384719))

    def test_indexed_series(self):
        got = rules.indexed_series(["Leg_0", "Leg_1", "Leg_2", "axis0", "axis1", "axis2", "axis3"])
        self.assertEqual(sorted(len(v) for v in got.values()), [3, 4])

    def test_blender_duplicate_suffix_is_not_a_series(self):
        self.assertEqual(rules.indexed_series(["Cube", "Cube.001", "Cube.002", "Cube.003"]), {})

    def test_unrelated_numbers_are_not_a_series(self):
        self.assertEqual(rules.indexed_series(["Part 100", "Part 2400", "Part 73"]), {})

    def test_primitives(self):
        cases = {
            "cube": dict(verts=8, edges=12, faces=6, quad_frac=1.0, radius_cv=0.0),
            "uv_sphere": dict(verts=482, edges=992, faces=512, radius_cv=0.0),
            "cylinder": dict(verts=64, edges=96, faces=34, quad_frac=32 / 34, radius_cv=0.0),
            "cone": dict(verts=33, edges=64, faces=33, tri_frac=32 / 33, radius_cv=0.15),
            "icosphere": dict(verts=42, edges=120, faces=80, radius_cv=0.0),
        }
        for want, mesh in cases.items():
            self.assertEqual(rules.classify_primitive(mesh), want)

    def test_pyramid_on_a_box_is_not_a_cone(self):
        mesh = dict(verts=9, edges=16, faces=9, tri_frac=4 / 9, quad_frac=5 / 9, radius_cv=0.3)
        self.assertIsNone(rules.classify_primitive(mesh))

    def test_generator_words_do_not_fire_on_ordinary_words(self):
        for word in ("shape_keys", "falloff_shape", "Meshyard", "striped", "Rodina", "trellised"):
            self.assertEqual(rules.generator_hits([word], MARKERS), [], word)

    def test_generator_words(self):
        for word in ("tripo_node_3f2a", "https://tripo3d.ai", "libmeshy", "Meshy_AI_robot_1221", "hunyuan3d_out"):
            self.assertTrue(rules.generator_hits([word], MARKERS), word)
        self.assertTrue(rules.generator_hits(["Garden Trellis"], MARKERS)[0][2])  # flagged as ambiguous


class BlendRules(unittest.TestCase):
    def test_empty_scene_finds_nothing(self):
        v = rules.verdict(rules.score_blend(blend_facts(), MARKERS))
        self.assertEqual((v["direct"], v["env"], v["scripted_points"], v["genmesh"]), (0, False, 0, 0))
        self.assertIn("흔적을 찾지 못함", v["headline"][0])

    def test_addon_properties_are_environment_not_content(self):
        facts = blend_facts(scenes=[{"name": "Scene", "props": {"custom": {}, "system": {"blendermcp_server_running": 1}}}])
        found = rules.score_blend(facts, MARKERS)
        self.assertEqual(ids(found, "env"), {"blend.mcp_env"})
        v = rules.verdict(found)
        self.assertEqual(v["direct"], 0)
        self.assertTrue(v["env"])

    def test_stored_key_is_warned_about_without_its_value(self):
        props = {"custom": {}, "system": {"blendermcp_hyper3d_api_key": {"redacted": True, "length": 40, "empty": False}}}
        found = rules.score_blend(blend_facts(scenes=[{"name": "Scene", "props": props}]), MARKERS)
        self.assertIn("blend.secret_in_file", ids(found, "warning"))

    def test_empty_key_is_not_a_leak(self):
        props = {"custom": {}, "system": {"blendermcp_hyper3d_api_key": {"redacted": True, "length": 0, "empty": True}}}
        found = rules.score_blend(blend_facts(scenes=[{"name": "Scene", "props": props}]), MARKERS)
        self.assertNotIn("blend.secret_in_file", ids(found))

    def test_mcp_fetched_asset(self):
        o = obj("rock", props={"custom": {"polyhaven_id": "rock_01"}, "system": {}})
        found = rules.score_blend(blend_facts(objects=[o]), MARKERS)
        self.assertIn("blend.mcp_asset", ids(found, "direct"))

    def test_round_transforms(self):
        objects = [obj("Part_%s" % c, loc=(i * 0.5, 0.25, 1.5), scale=(0.1, 0.2, 0.3)) for i, c in enumerate("abcd")]
        self.assertIn("blend.round_transforms", ids(rules.score_blend(blend_facts(objects=objects), MARKERS), "scripted"))

    def test_dragged_transforms_are_not_flagged(self):
        objects = [obj("Cube.%03d" % i, loc=(1.2384719 + i, -0.4471203, 2.9918347), scale=(1.1372, 1.1372, 1.1372))
                   for i in range(4)]
        found = rules.score_blend(blend_facts(objects=objects), MARKERS)
        self.assertNotIn("blend.round_transforms", ids(found))
        self.assertIn("blend.dragged_transforms", ids(found, "context"))

    def test_factory_camera_is_ignored(self):
        cam = obj("Camera", loc=(7.358891, -6.925791, 4.958309), rot=(63.5593, 0.0, 46.6919))
        self.assertEqual(rules.verdict(rules.score_blend(blend_facts(objects=[cam]), MARKERS))["scripted_points"], 0)

    def test_nodes_stacked_at_origin(self):
        tree = {"owner": "material", "name": "M", "nodes": 2, "free_nodes": 2, "overlapping": 2, "at_origin": 2, "round_locations": 2}
        self.assertIn("blend.node_overlap", ids(rules.score_blend(blend_facts(node_trees=[tree]), MARKERS), "scripted"))

    def test_overlap_away_from_origin_is_not_flagged(self):
        # seen in Blender's own node asset files: two nodes at the same dragged position
        tree = {"owner": "node_group", "name": "G", "nodes": 28, "free_nodes": 20, "overlapping": 2, "at_origin": 0, "round_locations": 3}
        self.assertEqual(ids(rules.score_blend(blend_facts(node_trees=[tree]), MARKERS), "scripted"), set())

    def test_embedded_script_that_names_the_objects(self):
        body = "import bpy\nbpy.ops.mesh.primitive_cube_add()\nbpy.context.object.name = 'Robot_Body'\n"
        facts = blend_facts(objects=[obj("Robot_Body")], texts=[{"name": "gen.py", "body": body, "filepath": ""}])
        found = [f for f in rules.score_blend(facts, MARKERS) if f["id"] == "blend.embedded_script"]
        self.assertEqual(found[0]["strength"], 3)

    def test_rig_ui_script_is_only_context(self):
        body = "import bpy\nrig_id = 'abc'\nclass RigUI(bpy.types.Panel):\n    pass\nbpy.utils.register_class(RigUI)\n"
        found = rules.score_blend(blend_facts(texts=[{"name": "rig_ui.py", "body": body, "filepath": ""}]), MARKERS)
        self.assertEqual(ids(found), {"blend.text_block"})

    def test_style_alone_never_scores(self):
        objects = [obj(n, loc=(1.2384719, 0.3371, 2.2291)) for n in ("Hull", "Mast", "Sail", "Keel", "Rudder")]
        found = rules.score_blend(blend_facts(objects=objects), MARKERS)
        self.assertIn("blend.all_named", ids(found, "style"))
        self.assertEqual(rules.verdict(found)["scripted_points"], 0)

    def test_generated_mesh_shape_and_cad_tessellation(self):
        gen = {"name": "model", "users": 1, "verts": 30000, "edges": 90000, "faces": 60000, "tri_frac": 1.0,
               "uv_layers": 1, "uv_split_ratio": 2.4, "edge_len_cv": 0.35, "materials": ["m"], "shape_keys": 0}
        cad = dict(gen, name="bracket", uv_layers=0, uv_split_ratio=0, edge_len_cv=3.4)
        img = {"name": "tex", "size": [2048, 2048], "filepath": "", "packed": True}
        found = rules.score_blend(blend_facts(meshes=[gen, cad], images=[img],
                                              objects=[obj("model"), obj("bracket")]), MARKERS)
        self.assertEqual({f["id"] for f in found if "model" in f["title"]}, {"blend.generated_mesh_shape"})
        self.assertEqual({f["id"] for f in found if "bracket" in f["title"]}, {"blend.cad_tessellation"})

    def test_rodin_name_set(self):
        facts = blend_facts(objects=[obj("model")], images=[{"name": "texture_metallic-texture_roughness", "size": [2048, 2048], "filepath": ""}])
        self.assertIn("blend.generator_name_set", ids(rules.score_blend(facts, MARKERS), "direct"))


def rhino_facts(**over):
    facts = {"kind": "3dm", "file": "x.3dm", "application": {"name": "Rhinoceros 8", "details": "", "url": ""},
             "start_section_comments": "", "revision": 14, "created": "a", "last_edited": "b", "notes": "",
             "counts": {"views": 4}, "document_strings": {}, "layers": [{"name": "Default", "user_strings": {}}],
             "objects": [], "object_types": {}, "materials": []}
    facts.update(over)
    return facts


class RhinoRules(unittest.TestCase):
    def test_hand_file_finds_nothing(self):
        objects = [{"type": "Brep", "name": "", "bbox": [1.2384, 0.337, 2.229, 9.18274, 4.4172, 7.3391]} for _ in range(6)]
        v = rules.verdict(rules.score_3dm(rhino_facts(objects=objects), MARKERS))
        self.assertEqual((v["direct"], v["env"], v["scripted_points"]), (0, False, 0))

    def test_library_written_file(self):
        facts = rhino_facts(application={"name": "", "details": "", "url": ""},
                            start_section_comments="3DM I/O processor: OpenNURBS toolkit version 1")
        found = rules.score_3dm(facts, MARKERS)
        self.assertIn("3dm.written_by_library", ids(found, "writer"))
        self.assertNotIn("3dm.hand_work", ids(found))  # rhino3dm adds the Default layer itself
        self.assertEqual(rules.verdict(found)["scripted_points"], 0)

    def test_short_id_alone_is_environment(self):
        objects = [{"type": "Brep", "name": "", "user_strings": {"short_id": "21143055"}} for _ in range(3)]
        found = rules.score_3dm(rhino_facts(objects=objects), MARKERS)
        self.assertIn("3dm.mcp_env", ids(found, "env"))
        self.assertEqual(rules.verdict(found)["direct"], 0)

    def test_full_metadata_is_direct(self):
        strings = {"short_id": "21143055", "created_at": "1766300000.1", "bbox": "[...]", "type": "Brep"}
        found = rules.score_3dm(rhino_facts(objects=[{"type": "Brep", "name": "Brep_21143055", "user_strings": strings}]), MARKERS)
        self.assertIn("3dm.mcp_user_text", ids(found, "direct"))

    def test_created_at_without_short_id_is_not_the_mcp_server(self):
        found = rules.score_3dm(rhino_facts(objects=[{"type": "Brep", "name": "", "user_strings": {"created_at": "2024"}}]), MARKERS)
        self.assertNotIn("3dm.mcp_user_text", ids(found))

    def test_annotation_layer_and_design_memory(self):
        facts = rhino_facts(layers=[{"name": "MCP_Annotations", "user_strings": {}}], document_strings={"ai:brief": "a tower"})
        found = rules.score_3dm(facts, MARKERS)
        self.assertIn("3dm.mcp_env", ids(found, "env"))
        self.assertIn("3dm.mcp_user_text", ids(found, "direct"))

    def test_notes_mention(self):
        self.assertIn("3dm.notes_mention", ids(rules.score_3dm(rhino_facts(notes="Massing generated with Claude via MCP"), MARKERS)))


def write_glb(path, doc):
    body = json.dumps(doc).encode()
    body += b" " * (-len(body) % 4)
    with open(path, "wb") as handle:
        handle.write(b"glTF" + struct.pack("<II", 2, 20 + len(body)) + struct.pack("<I4s", len(body), b"JSON") + body)


class Gltf(unittest.TestCase):
    def run_doc(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.glb")
            write_glb(path, doc)
            return rules.score_glb(detect.probe_gltf(path), MARKERS)

    def test_tripo_generator(self):
        found = self.run_doc({"asset": {"version": "2.0", "generator": "https://tripo3d.ai"}, "nodes": [{"name": "tripo_node_ab12"}]})
        self.assertEqual(max(f["strength"] for f in found if f["tier"] == "direct"), 3)

    def test_trimesh_writer(self):
        found = self.run_doc({"asset": {"version": "2.0", "generator": "https://github.com/mikedh/trimesh"},
                              "nodes": [{"name": "world"}, {"name": "geometry_0"}]})
        self.assertIn("glb.written_by_library", ids(found, "writer"))
        self.assertIn("glb.generator_name_set", ids(found, "direct"))

    def test_blender_export_is_only_context(self):
        found = self.run_doc({"asset": {"version": "2.0", "generator": "Khronos glTF Blender I/O v4.3.47"}, "nodes": [{"name": "Chair"}]})
        self.assertEqual({f["tier"] for f in found}, {"context"})


class RawScan(unittest.TestCase):
    def test_markers_in_plain_and_gzip(self):
        import gzip
        payload = b"BLENDER-v300REND" + b"\0" * 40 + b"blendermcp_server_running\0import bpy\n"
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("a.blend", payload), ("b.blend", gzip.compress(payload))):
                path = os.path.join(tmp, name)
                with open(path, "wb") as handle:
                    handle.write(data)
                raw = detect.raw_scan(path, MARKERS)
                self.assertEqual(raw["marker_counts"]["blendermcp_"], 1)
                self.assertEqual(raw["blender_header_version"], "300")
                self.assertEqual(ids(rules.score_raw(raw, MARKERS, probe_ran=False), "env"), {"raw.blendermcp"})
                self.assertEqual(rules.score_raw(raw, MARKERS, probe_ran=True), [])


class Redaction(unittest.TestCase):
    HIDE = [
        'API_KEY = "%s"', "api_key='%s'", 'API_KEY: str = "%s"', 'TRIPO_KEY = "%s"', '{"api_key": "%s"}',
        'os.environ["MESHY_API_KEY"] = "%s"', 'os.getenv("MESHY_API_KEY", "%s")', 'client = Client(token="%s")',
        'setattr(scene, "blendermcp_hyper3d_api_key", "%s")', 'api_key = f"%s"', 'api_key = """%s"""',
        'API_KEY = (\n    "%s"\n)', "export TRIPO_API_KEY=%s", "# api key: %s", "python run.py --api-key %s",
        '{"Authorization": "Bearer %s"}', "curl -H 'Authorization: Bearer %s'", "https://x.test/a?size=2&token=%s",
        "https://user:%s@x.test/repo", '"{\\"api_key\\": \\"%s\\"}"', 'x = "%s"', 'API_KEY = "%s',
        "scene.api_key = '%s'", "SECRET_2 = '%s'",
    ]
    KEEP = [
        'API_KEY = os.environ["TRIPO_API_KEY"]', 'api_key = scene.blendermcp_hyper3d_api_key', 'API_KEY = "YOUR_API_KEY"',
        'api_key = ""', 'headers = {"Authorization": f"Bearer {API_KEY}"}', 'key_light = "Key_Light_01"',
        'SECRET_DOOR = "Secret_Door_12"', 'author = "Jane Smith"', 'token_count = 128', 'ob.shape_key_add(name="Smile")',
        'key = "Robot_Body"', 'for key, value in items: print(key, value)', "tripo_mesh_3f2b1c9a-8d7e-4f60-9a1b-2c3d4e5f6071",
        "rock_moss_set_01", 'bpy.ops.object.select_all(action="SELECT")', "https://polyhaven.com/a/rock_moss_set_01",
        "//textures/skin_basecolor_2048.png", "task-based-lighting-setup-2024", 'layout.prop(scene, "api_key", text="API Key")',
        '"""Creates a basic rectangle widget."""', 'scene_key = "rig_layers2_settings"',
        'access_token:\n    icon = "LOCKED"',
        "get_secret('TRIPO_API_KEY')", 'sorted(names, key=lambda n: n.lower())',
    ]

    def test_hides_credentials(self):
        for template in self.HIDE:
            clean, count = redact.scrub(template % FAKE)
            self.assertNotIn(FAKE[5:14], clean, template)
            self.assertGreaterEqual(count, 1, template)

    def test_hides_known_formats_without_context(self):
        for head in ("sk" + "-", "gh" + "p_", "ts" + "k_", "ms" + "y_", "h" + "f_", "AK" + "IA", "github" + "_pat_"):
            body = "ABCDEFGH12345678" if head.startswith("AK") else FAKE
            clean, count = redact.scrub("left %s%s right" % (head, body))
            self.assertEqual((clean.startswith("left <"), clean.endswith("> right"), count), (True, True, 1), head)
        pem = "-----BEGIN RSA PRIVATE" + " KEY-----\n%s\n-----END RSA PRIVATE" % FAKE + " KEY-----"
        self.assertNotIn(FAKE, redact.scrub("a\n" + pem + "\nb")[0])
        self.assertNotIn("hunter two", redact.scrub('password = "hunter two"')[0])

    def test_leaves_ordinary_text_alone(self):
        for text in self.KEEP:
            self.assertEqual(redact.scrub(text), (text, 0))

    def test_second_pass_changes_nothing(self):
        for template in self.HIDE:
            once = redact.scrub(template % FAKE)[0]
            self.assertEqual(redact.scrub(once), (once, 0), template)

    def test_long_input_is_fast(self):
        started = time.time()
        for text in ("a" * 200000, "key" * 60000, "-" * 200000, "token = '" * 20000, "a_key." * 30000):
            redact.scrub(text)
        self.assertLess(time.time() - started, 10)

    def test_report_from_unscrubbed_facts(self):
        body = 'import bpy\nAPI_KEY = "%s"\nbpy.ops.mesh.primitive_cube_add()\n' % FAKE
        found = rules.score_blend(blend_facts(texts=[{"name": "a.py", "body": body}]), MARKERS)
        self.assertNotIn(FAKE, json.dumps(found, ensure_ascii=False))

    def test_old_facts_file(self):
        body = 'import bpy\nAPI_KEY = "%s"\nbpy.ops.mesh.primitive_cube_add()\n' % FAKE
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "facts.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(blend_facts(texts=[{"name": "a.py", "body": body}]), handle)
            trace = detect.analyse(path, argparse.Namespace(facts=path, sessions=None), MARKERS)
        self.assertNotIn(FAKE, json.dumps(trace, ensure_ascii=False))
        self.assertIn("blend.secret_in_text", ids(trace["findings"], "warning"))

    def test_byte_scan(self):
        line = ("x" * 100 + ' TRIPO_API_KEY = "%s"  # tripo3d' % FAKE).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.blend")
            with open(path, "wb") as handle:
                handle.write(b"BLENDER-v300REND\0" + line + b"\n\0")
            raw = detect.raw_scan(path, MARKERS)
        self.assertEqual(len(raw["generator_strings"]), 1)
        self.assertIn("TRIPO", raw["generator_strings"][0])
        self.assertNotIn(FAKE[5:14], json.dumps(raw))

    def test_gltf_extras(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.glb")
            write_glb(path, {"asset": {"version": "2.0", "generator": "x"},
                             "nodes": [{"name": "a", "extras": {"service": "tripo", "api_key": FAKE}}]})
            trace = detect.analyse(path, argparse.Namespace(facts=None, sessions=None), MARKERS)
        self.assertNotIn(FAKE, json.dumps(trace, ensure_ascii=False))
        self.assertIn("glb.secret_in_text", ids(trace["findings"], "warning"))


class Sessions(unittest.TestCase):
    NAMES = ["Robot_Body", "Robot_Antenna", "로봇_머리", "Robot_Platform", "Robot_Wheel", "Cube", "Light"]
    CODE = "import bpy; o.name='Robot_Body'; p.name='Robot_Antenna'; q.name='로봇_머리'"

    def run_logs(self, build, compress=False):
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "robot.blend")
            open(model, "wb").close()
            saved = time.time() - 90 * 3600
            os.utime(model, (saved, saved))
            stamp = lambda hours: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(saved + hours * 3600))
            logs = os.path.join(tmp, "logs")
            os.makedirs(logs)
            for name, records in build(stamp).items():
                body = "".join(json.dumps(r) + "\n" for r in records).encode()
                if compress:
                    half = len(body) // 2  # two frames, as real writers produce
                    name, body = name + ".zst", zstd_compress(body[:half]) + zstd_compress(body[half:])
                with open(os.path.join(logs, name), "wb") as handle:
                    handle.write(body)
            return session_link.search(self.NAMES, [logs], file_path=model)

    def claude(self, ts, text, kind="tool_use"):
        block = {"type": "tool_use", "name": "mcp__blender__execute_blender_code", "input": {"code": text}} \
            if kind == "tool_use" else {"type": "tool_result", "content": text}
        return {"type": "assistant" if kind == "tool_use" else "user", "timestamp": ts, "message": {"content": [block]}}

    def codex(self, ts, text):
        return {"type": "response_item", "timestamp": ts,
                "payload": {"type": "function_call", "name": "exec", "arguments": json.dumps({"cmd": text})}}

    def test_call_before_save_links_in_both_formats(self):
        link = self.run_logs(lambda t: {"a.jsonl": [self.claude(t(-0.5), self.CODE)], "b.jsonl": [self.codex(t(-0.2), self.CODE)]})
        self.assertEqual(link["distinctive_names"], 5)
        self.assertEqual([s["names"] for s in link["sessions"]], [["Robot_Antenna", "Robot_Body", "로봇_머리"]] * 2)
        found = session_link.to_findings(link)
        v = rules.verdict(found)
        self.assertEqual((found[0]["tier"], v["session"], v["direct"]), ("session", 3, 0))

    def test_reading_the_file_or_later_or_undated_lines_do_not_link(self):
        undated = self.claude("x", self.CODE)
        undated.pop("timestamp")
        link = self.run_logs(lambda t: {"r.jsonl": [self.claude(t(-0.5), self.CODE, "tool_result")],
                                        "l.jsonl": [self.claude(t(+5), self.CODE)], "u.jsonl": [undated],
                                        "c.jsonl": [self.claude(t(-1), "echo Robot_Body Robot_Antenna")]})
        self.assertEqual((link["files_scanned"], link["sessions"]), (4, []))

    def test_ancestor_session_ranks_below_and_stays_weak(self):
        more = self.CODE + "; 'Robot_Platform'; 'Robot_Wheel'"
        link = self.run_logs(lambda t: {"old.jsonl": [self.claude(t(-400), more)], "new.jsonl": [self.codex(t(-1), self.CODE)]})
        self.assertEqual([os.path.basename(s["log"]) for s in link["sessions"]], ["new.jsonl", "old.jsonl"])
        self.assertEqual([f["strength"] for f in session_link.to_findings(link)], [3, 1])

    def test_compressed_logs(self):
        if zstd_compress is None:
            self.skipTest("no zstd module to write the fixture")
        link = self.run_logs(lambda t: {"z.jsonl": [self.codex(t(-1), self.CODE)]}, compress=True)
        self.assertEqual((link["files_scanned"], len(link["sessions"])), (1, 1))

    def test_no_distinctive_names(self):
        link = session_link.search(["Cube", "Cube.001", "Light"], [], file_path=None)
        self.assertEqual(link["sessions"], [])
        self.assertIn("note", link)


class SkippedChecks(unittest.TestCase):
    """A check that did not run is named in the report."""

    def analyse(self, name, content, **over):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
            args = argparse.Namespace(facts=None, no_blender=True, blender=None, timeout=300, sessions=None)
            for key, value in over.items():
                setattr(args, key, path if value == "SELF" else value)
            return detect.analyse(path, args, MARKERS)

    def notes(self, trace, word):
        found = [n for n in trace["notes"] if word in n]
        for note in found:
            self.assertIn("주의: " + note, detect.render(trace))
        return found

    def test_sessions_not_compared_without_the_full_check(self):
        for name in ("part.stl", "part.blend"):
            trace = self.analyse(name, "solid part", sessions=[])
            self.assertEqual(len(self.notes(trace, "대조하지 않았다")), 1, name)
            self.assertNotIn("sessions", trace)
        self.assertEqual(self.notes(self.analyse("part.stl", "solid part"), "대조하지 않았다"), [])  # not asked for

    def test_sessions_compared_has_no_such_note(self):
        facts = json.dumps(blend_facts(objects=[obj("Robot_Body")]))
        with tempfile.TemporaryDirectory() as logs:
            trace = self.analyse("f.json", facts, facts="SELF", sessions=[logs])
        self.assertIn("sessions", trace)
        self.assertEqual(self.notes(trace, "대조하지 않았다"), [])

    def test_mesh_too_big_to_measure(self):
        big = {"name": "Statue", "users": 1, "verts": 1200000, "edges": 3600000, "faces": 2400000}
        small = dict(big, name="Rock", faces=6000, tri_frac=0.5)
        unused = dict(big, name="Leftover", users=0)
        trace = self.analyse("f.json", json.dumps(blend_facts(meshes=[big, small, unused])), facts="SELF")
        found = self.notes(trace, "생성형 메시인지 검사하지 않았다")
        self.assertEqual(len(found), 1)
        self.assertIn("Statue (면 2,400,000개)", found[0])
        self.assertNotIn("Rock", found[0])
        self.assertNotIn("Leftover", found[0])
        trace = self.analyse("f.json", json.dumps(blend_facts(meshes=[small])), facts="SELF")
        self.assertEqual(self.notes(trace, "생성형 메시인지 검사하지 않았다"), [])


class Files(unittest.TestCase):
    """End to end on real files."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.blender = detect.find_blender()
        if cls.blender:
            subprocess.run([cls.blender, "-b", "--factory-startup", "--python",
                            os.path.join(HERE, "make_fixtures_blender.py"), "--", cls.tmp.name],
                           capture_output=True, timeout=600)
        try:
            import rhino3dm  # noqa: F401
            cls.rhino = True
            subprocess.run([sys.executable, os.path.join(HERE, "make_fixtures_rhino.py"), cls.tmp.name],
                           capture_output=True, timeout=120)
        except ImportError:
            cls.rhino = False

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def analyse(self, name, **over):
        args = argparse.Namespace(facts=None, no_blender=False, blender=None, timeout=300, sessions=None)
        for key, value in over.items():
            setattr(args, key, value)
        return detect.analyse(os.path.join(self.tmp.name, name), args, MARKERS)

    def need(self, what):
        if not what:
            self.skipTest("Blender or rhino3dm not available")

    def test_scripted_scene(self):
        self.need(self.blender)
        trace = self.analyse("scripted_scene.blend")
        got = ids(trace["findings"], "scripted")
        self.assertLessEqual({"blend.embedded_script", "blend.round_transforms", "blend.node_overlap",
                              "blend.stock_primitives", "blend.indexed_names", "blend.typed_vertices"}, got)
        self.assertEqual(trace["verdict"]["direct"], 0)  # scripted is not upgraded to LLM
        self.assertIn("강함", trace["verdict"]["headline"][0])

    def test_hand_like_scene_is_quiet(self):
        self.need(self.blender)
        v = self.analyse("hand_like.blend")["verdict"]
        self.assertEqual((v["direct"], v["env"], v["scripted_points"], v["genmesh"]), (0, False, 0, 0))

    def test_mcp_environment(self):
        self.need(self.blender)
        trace = self.analyse("mcp_env.blend")
        self.assertLessEqual({"blend.mcp_env", "blend.mcp_asset", "blend.secret_in_file"}, ids(trace["findings"]))
        self.assertNotIn("FIXTURE-NOT-A-REAL-KEY", json.dumps(trace, ensure_ascii=False))
        self.assertNotIn("FIXTURE-NOT-A-REAL-KEY", detect.render(trace))

    def test_key_in_stored_script(self):
        """Nothing the command prints or writes may contain the key."""
        self.need(self.blender)
        model = os.path.join(self.tmp.name, "script_key.blend")
        out = os.path.join(self.tmp.name, "out")
        for flags in ([], ["--json"], ["--no-blender"]):
            done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "detect.py"), model, "--out", out] + flags,
                                  capture_output=True, text=True, encoding="utf-8", timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn(FAKE[5:14], done.stdout + done.stderr)
            for name in os.listdir(out):
                with open(os.path.join(out, name), encoding="utf-8") as handle:
                    self.assertNotIn(FAKE[5:14], handle.read(), name)
        trace = self.analyse("script_key.blend")
        self.assertLessEqual({"blend.secret_in_text", "blend.embedded_script"}, ids(trace["findings"]))
        script = next(f for f in trace["findings"] if f["id"] == "blend.embedded_script")
        self.assertIn("Statue_Base", script["evidence"][0])  # name matching still works
        self.assertEqual(sum(e["count"] for e in trace["facts"]["hidden_secrets"]), 4)

    def test_mcp_environment_by_byte_scan_alone(self):
        self.need(self.blender)
        trace = self.analyse("mcp_env.blend", no_blender=True)
        if trace["raw"].get("unreadable"):
            self.skipTest("no zstd decompressor in this Python")
        self.assertIn("raw.blendermcp", ids(trace["findings"], "env"))

    def test_no_probe_is_undecided_not_clean(self):
        self.need(self.blender)
        v = self.analyse("hand_like.blend", no_blender=True)["verdict"]
        self.assertFalse(v["complete"])
        self.assertIn("판단 보류", v["headline"][-1])

    def test_generated_like_mesh(self):
        self.need(self.blender)
        trace = self.analyse("generated_like.blend")
        self.assertEqual(ids(trace["findings"], "genmesh"), {"blend.generated_mesh_shape"})
        self.assertEqual(trace["verdict"]["scripted_points"], 0)

    def test_rhino_scripted(self):
        self.need(self.rhino)
        trace = self.analyse("scripted.3dm")
        self.assertLessEqual({"3dm.written_by_library", "3dm.indexed_names", "3dm.generation_keys", "3dm.secret_in_file"},
                             ids(trace["findings"]))
        self.assertNotIn("FIXTURE-NOT-A-REAL-KEY", json.dumps(trace, ensure_ascii=False))

    def test_rhino_plain(self):
        self.need(self.rhino)
        trace = self.analyse("plain.3dm")
        self.assertEqual((ids(trace["findings"], "writer"), ids(trace["findings"], "scripted")), ({"3dm.written_by_library"}, set()))
        self.assertEqual(trace["verdict"]["direct"], 0)


if __name__ == "__main__":
    unittest.main()
