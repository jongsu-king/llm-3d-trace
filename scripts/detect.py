#!/usr/bin/env python3
"""Look for traces of LLM / MCP / script / generator involvement in 3D files.

    python detect.py FILE [FILE ...] [options]

Supported: .blend (Blender), .3dm (Rhino), .glb / .gltf.

  --out DIR         also write <name>.facts.json and <name>.trace.json there
  --json            print the trace as JSON instead of the Korean report
  --blender PATH    Blender executable (else $BLENDER, PATH, usual install places)
  --no-blender      skip the Blender probe, do the byte scan only
  --facts FILE      score a facts JSON made earlier (e.g. by blend_probe.py in a live session)
  --sessions [DIR ...]
                    also search local LLM session logs for code that created
                    the names found in the file (default roots if no DIR given)
  --timeout SEC     Blender probe time limit (default 300)

Nothing is modified. .blend files are opened with --factory-startup
--disable-autoexec, so scripts stored inside them do not run.
Exit status: 0 ran, 2 a file could not be read.
"""

import argparse
import gzip
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import redact  # noqa: E402
import rules  # noqa: E402

TIER_TITLES = [
    ("session", "세션 기록 (이 컴퓨터의 LLM 대화 기록과 대조)"),
    ("direct", "직접 흔적 (도구·생성기의 이름이나 표식)"),
    ("env", "환경 흔적 (저장 당시 설치·실행돼 있던 것)"),
    ("writer", "저장 방식 (파일을 쓴 프로그램)"),
    ("scripted", "스크립트 생성 정황 (코드로 만든 장면의 흔적)"),
    ("genmesh", "생성형 메시 정황 (메시 형태)"),
    ("style", "문체·습관 (단독으로는 판정에 쓰지 않음)"),
    ("context", "참고 (손 작업 흔적, 저장 프로그램 등)"),
    ("warning", "주의"),
]
STRENGTH = {1: "약함", 2: "보통", 3: "강함"}


# --------------------------------------------------------------------------
# raw bytes
# --------------------------------------------------------------------------

def _decompress(data):
    """Blender writes plain, gzip (<3.0) or zstd (3.0+) files."""
    if data[:2] == b"\x1f\x8b":
        return gzip.decompress(data), "gzip"
    if data[:4] == b"\x28\xb5\x2f\xfd":
        try:
            import compression.zstd as zstd  # Python 3.14+
            return zstd.decompress(data), "zstd"
        except ImportError:
            pass
        try:
            import zstandard
            # Blender writes many frames; a plain decompressobj stops after the first
            return zstandard.ZstdDecompressor().stream_reader(data, read_across_frames=True).read(), "zstd"
        except ImportError:
            pass
        exe = shutil.which("zstd")
        if exe:
            done = subprocess.run([exe, "-dc"], input=data, capture_output=True)
            if done.returncode == 0:
                return done.stdout, "zstd"
        return None, "zstd (풀 수 없음: Python 3.14+, zstandard 모듈, zstd 명령 중 하나가 필요)"
    return data, "none"


def raw_scan(path, markers):
    with open(path, "rb") as handle:
        data = handle.read()
    plain, compression = _decompress(data)
    raw = {"bytes": len(data), "compression": compression, "marker_counts": {}, "generator_strings": []}
    if plain is None:
        raw["unreadable"] = True
        return raw
    head = plain[:32]
    m = re.match(rb"BLENDER(?:\d\d-\d\dv(\d{4})|[_-][vV](\d{3}))", head)
    if m:
        raw["blender_header_version"] = (m.group(1) or m.group(2)).decode()
    for marker in markers.get("raw_byte_markers", []):
        term = marker["bytes"].encode()
        raw["marker_counts"][marker["bytes"]] = plain.count(term) + plain.count(term.decode().encode("utf-16-le"))
    # generator names: only as whole printable runs, to keep coincidences down
    seen = set()
    for run in re.findall(rb"[\x20-\x7e]{5,}", plain):
        text = run.decode("ascii")
        if text in seen:
            continue
        for g in markers.get("generator_terms", []):
            if not g.get("ambiguous") and re.search(g["regex"], text):
                seen.add(text)
                # hide keys in the whole run first: a cut could split one
                clean = redact.scrub(text)[0]
                at = re.search(g["regex"], clean)
                start = max(0, at.start() - 40) if at else 0
                raw["generator_strings"].append("%s  ← %s" % (clean[start:start + 90], g["tool"]))
                break
        if len(raw["generator_strings"]) >= 20:
            break
    return raw


# --------------------------------------------------------------------------
# probes
# --------------------------------------------------------------------------

def find_blender(explicit=None):
    candidates = [explicit, os.environ.get("BLENDER"), shutil.which("blender"),
                  "/Applications/Blender.app/Contents/MacOS/Blender",
                  os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender"),
                  "/usr/bin/blender", "/snap/bin/blender", "/opt/blender/blender"]
    for root in (os.environ.get("PROGRAMFILES", r"C:\Program Files"),):
        base = os.path.join(root, "Blender Foundation")
        if os.path.isdir(base):
            for name in sorted(os.listdir(base), reverse=True):
                candidates.append(os.path.join(base, name, "blender.exe"))
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def probe_blend(path, blender, timeout):
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "facts.json")
        cmd = [blender, "-b", "--factory-startup", "--disable-autoexec", path,
               "--python", os.path.join(HERE, "blend_probe.py"), "--", "--out", out]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if not os.path.isfile(out):
            tail = (done.stdout or "")[-600:] + (done.stderr or "")[-600:]
            raise RuntimeError("Blender 프로브가 결과를 쓰지 못했다:\n" + tail)
        with open(out, encoding="utf-8") as handle:
            return json.load(handle)


def probe_gltf(path):
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:4] == b"glTF":
        _version, _length = struct.unpack_from("<II", data, 4)
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
        if chunk_type != b"JSON":
            raise RuntimeError("GLB의 첫 청크가 JSON이 아니다")
        doc = json.loads(data[20:20 + chunk_len].decode("utf-8"))
    else:
        doc = json.loads(data.decode("utf-8"))
    names, extras = [], []
    for key in ("nodes", "meshes", "materials", "images", "textures", "scenes", "animations"):
        for item in doc.get(key, []) or []:
            if isinstance(item, dict):
                if item.get("name"):
                    names.append(str(item["name"]))
                if item.get("uri") and not str(item["uri"]).startswith("data:"):
                    names.append(str(item["uri"]))
                if item.get("extras") is not None:
                    extras.append(json.dumps(item["extras"], ensure_ascii=False)[:300])
    asset = doc.get("asset") or {}
    if asset.get("extras") is not None:
        extras.append(json.dumps(asset["extras"], ensure_ascii=False)[:300])
    if doc.get("extras") is not None:
        extras.append(json.dumps(doc["extras"], ensure_ascii=False)[:300])
    accessors = doc.get("accessors", []) or []
    triangles = 0
    for mesh in doc.get("meshes", []) or []:
        for prim in mesh.get("primitives", []) or []:
            if prim.get("mode", 4) != 4:
                continue
            idx = prim.get("indices")
            if idx is not None and idx < len(accessors):
                triangles += accessors[idx].get("count", 0) // 3
            else:
                pos = (prim.get("attributes") or {}).get("POSITION")
                if pos is not None and pos < len(accessors):
                    triangles += accessors[pos].get("count", 0) // 3
    return {
        "kind": "glb", "file": path,
        "asset": {k: asset.get(k) for k in ("generator", "version", "copyright")},
        "names": names[:5000], "extras_strings": extras[:200],
        "mesh_count": len(doc.get("meshes", []) or []), "triangles": triangles,
        "material_count": len(doc.get("materials", []) or []), "image_count": len(doc.get("images", []) or []),
        "extensions_used": doc.get("extensionsUsed", []),
    }


def names_from_facts(facts):
    names = []
    kind = facts.get("kind")
    if kind == "blend":
        names += [o.get("name") for o in facts.get("objects", [])]
        names += [m.get("name") for m in facts.get("materials", [])]
        names += facts.get("collections", [])
    elif kind == "3dm":
        names += [o.get("name") for o in facts.get("objects", [])]
        names += [l.get("name") for l in facts.get("layers", [])]
    elif kind == "glb":
        names += facts.get("names", [])
    return [n for n in names if n]


# --------------------------------------------------------------------------
# one file
# --------------------------------------------------------------------------

def analyse(path, args, markers):
    ext = os.path.splitext(path)[1].lower()
    trace = {"file": path, "kind": ext.lstrip("."), "coverage": [], "notes": []}
    facts, findings = None, []

    if args.facts:
        with open(args.facts, encoding="utf-8") as handle:
            facts = redact.scrub_facts(json.load(handle))  # may come from an older version
        trace["kind"] = facts.get("kind", trace["kind"])
        trace["coverage"].append("미리 만든 facts 파일 (%s)" % os.path.basename(args.facts))
        raw = None
    else:
        raw = raw_scan(path, markers)
        trace["raw"] = raw
        trace["coverage"].append("바이트 검색")

    kind = trace["kind"]
    if kind == "blend":
        if facts is None and not args.no_blender:
            blender = find_blender(args.blender)
            if blender:
                try:
                    facts = probe_blend(path, blender, args.timeout)
                    trace["coverage"].append("Blender 프로브 (%s)" % facts.get("blender_running"))
                except Exception as exc:  # report, then fall back to the byte scan
                    trace["notes"].append("Blender 프로브 실패: %s" % str(exc)[:300])
            else:
                trace["notes"].append("Blender를 찾지 못해 바이트 검색만 했다. 변환값·노드·메시 검사는 빠졌다. --blender로 경로를 준다.")
        if facts is not None:
            findings += rules.score_blend(facts, markers)
            big = rules.unmeasured_meshes(facts)
            if big:
                trace["notes"].append("메시 %d개는 면이 너무 많아 생성형 메시인지 검사하지 않았다: %s" % (
                    len(big), rules._short(["%s (면 %s개)" % (m["name"], format(m["faces"], ",")) for m in big], 3)))
    elif kind == "3dm":
        if facts is None:
            try:
                import rhino_probe
                facts = rhino_probe.collect(path)
                trace["coverage"].append("rhino3dm 프로브 (%s)" % facts.get("rhino3dm"))
            except ImportError:
                trace["notes"].append("rhino3dm이 없어 바이트 검색만 했다. `uv run --with rhino3dm python detect.py …`로 돌리거나 `pip install rhino3dm` 뒤 다시 돌린다.")
            except Exception as exc:
                trace["notes"].append("rhino3dm 프로브 실패: %s" % str(exc)[:300])
        if facts is not None:
            findings += rules.score_3dm(facts, markers)
    elif kind in ("glb", "gltf"):
        if facts is None:
            facts = redact.scrub_facts(probe_gltf(path))
            trace["coverage"].append("glTF JSON 읽기")
        findings += rules.score_glb(facts, markers)
    else:
        trace["notes"].append("지원하지 않는 확장자다. 바이트 검색만 했다.")

    if raw is not None:
        if raw.get("unreadable"):
            trace["notes"].append("압축을 풀지 못해 바이트 검색을 못 했다 (%s)." % raw["compression"])
        findings += rules.score_raw(raw, markers, probe_ran=facts is not None)

    if args.sessions is not None and facts is None:
        trace["notes"].append("세션 기록을 대조하지 않았다. 대조할 이름을 본 검사에서 얻는데 본 검사를 하지 못했다. 일치하는 기록이 없다는 뜻이 아니다.")
    elif args.sessions is not None:
        import session_link
        roots = args.sessions or session_link.default_roots()
        link = session_link.search(names_from_facts(facts), roots, file_path=path)
        trace["sessions"] = link
        trace["coverage"].append("세션 기록 검색 (%d개 파일)" % link["files_scanned"])
        if link["files_skipped"]:
            trace["notes"].append("세션 기록 %d개를 읽지 못했다. 압축된 기록(.zst)이면 `--with zstandard`를 붙여 다시 돌린다." % link["files_skipped"])
        if link.get("note"):
            trace["notes"].append(link["note"])
        findings += session_link.to_findings(link)

    trace["facts"] = facts
    trace["findings"] = findings
    trace["verdict"] = rules.verdict(findings, complete=facts is not None)
    return trace


def render(trace):
    v = trace["verdict"]
    lines = ["# 출처 흔적 검사: %s" % os.path.basename(trace["file"]), ""]
    lines.append("검사 범위: " + ", ".join(trace["coverage"]))
    facts = trace.get("facts") or {}
    if facts.get("kind") == "blend":
        c = facts.get("counts", {})
        lines.append("저장한 Blender 버전 %s · 객체 %s · 메시 %s · 재질 %s · 텍스트 블록 %s" % (
            ".".join(str(x) for x in facts.get("file_saved_with", [])), c.get("objects"), c.get("meshes"),
            c.get("materials"), c.get("texts")))
    elif facts.get("kind") == "3dm":
        c = facts.get("counts", {})
        lines.append("객체 %s · 레이어 %s · 단위 %s · 리비전 %s" % (
            c.get("objects"), c.get("layers"), facts.get("units"), facts.get("revision")))
    for note in trace["notes"]:
        lines.append("주의: " + note)
    lines += ["", "## 판정", ""]
    lines += ["- " + h for h in v["headline"]]
    for w in v["warnings"]:
        lines.append("- 주의: " + w)
    for tier, title in TIER_TITLES:
        group = [f for f in trace["findings"] if f["tier"] == tier]
        if not group:
            continue
        lines += ["", "## " + title, ""]
        for f in sorted(group, key=lambda f: -f["strength"]):
            lines.append("- [%s] %s  `%s`" % (STRENGTH[f["strength"]], f["title"], f["id"]))
            for e in f["evidence"]:
                if e:
                    lines.append("    - " + e)
            if f["caveat"]:
                lines.append("    - 다른 설명: " + f["caveat"])
    lines += ["", "## 이 검사의 한계", ""]
    lines += ["- " + limit for limit in v["limits"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--out")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--blender")
    parser.add_argument("--no-blender", action="store_true")
    parser.add_argument("--facts")
    parser.add_argument("--sessions", nargs="*", default=None)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    if not args.files and not args.facts:
        parser.print_help()
        return 0
    markers = rules.load_markers()
    status = 0
    targets = args.files or [args.facts]
    results = []
    for path in targets:
        if not os.path.isfile(path):
            print("파일이 없다: %s" % path, file=sys.stderr)
            status = 2
            continue
        try:
            trace = analyse(path, args, markers)
        except Exception as exc:
            print("읽지 못했다: %s (%s)" % (path, exc), file=sys.stderr)
            status = 2
            continue
        results.append(trace)
        if args.out:
            os.makedirs(args.out, exist_ok=True)
            stem = os.path.join(args.out, os.path.basename(path))
            if trace.get("facts") is not None:
                with open(stem + ".facts.json", "w", encoding="utf-8") as handle:
                    json.dump(trace["facts"], handle, ensure_ascii=False)
            slim = {k: v for k, v in trace.items() if k != "facts"}
            with open(stem + ".trace.json", "w", encoding="utf-8") as handle:
                json.dump(slim, handle, ensure_ascii=False, indent=1)
    if args.json:
        print(json.dumps([{k: v for k, v in t.items() if k != "facts"} for t in results], ensure_ascii=False, indent=1))
    else:
        print("\n---\n\n".join(render(t) for t in results))
    return status


if __name__ == "__main__":
    sys.exit(main())
