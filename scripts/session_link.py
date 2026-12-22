#!/usr/bin/env python3
"""Find local LLM sessions whose tool calls carried code with this file's names.

This is the only check that can connect a file to an LLM: the agent's own
transcript, on this machine. A match counts only when all of these hold:

  * the name is inside a tool CALL (code the agent wrote), not inside a tool
    result or chat text, so a session that merely inspected the file is out;
  * that call also contains Blender / Rhino / CAD code;
  * the line has its own timestamp, and it is earlier than the file's save.

Matches within RECENT_HOURS of the save rank first. Older ones are usually a
previous version of the same model, whose names were inherited.

Reads Claude Code (~/.claude/projects) and Codex (~/.codex/sessions,
archived_sessions) logs, .jsonl and .jsonl.zst. Prints log paths, line
numbers, times, tool names and matched names; never message text.

    python session_link.py --names "Robot_Head,Left_Arm" [--file MODEL.blend] [DIR ...]
"""

import argparse
import calendar
import collections
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time

RECENT_HOURS = 24
CALL_MARKS = (b'"tool_use"', b'"function_call"', b'"custom_tool_call"', b'"local_shell_call"')
CODE_HINT = re.compile(r"\bbpy\b|bmesh|rhinoscriptsyntax|Rhino\.Geometry|scriptcontext|rhino3dm|\brs\.Add|"
                       r"cadquery|build123d|trimesh|openscad", re.I)
GENERIC = re.compile(r"^(cube|sphere|icosphere|cylinder|cone|torus|plane|circle|grid|suzanne|empty|camera|light|"
                     r"point|sun|spot|area|text|material|mesh|collection|default|layer \d+|world|scene|body|base|"
                     r"floor|ground|wall|table|chair|head|object)([ ._]?\d{1,3})?$", re.I)


def default_roots():
    home = os.path.expanduser("~")
    roots = [os.path.join(home, ".claude", "projects"), os.path.join(home, ".codex", "sessions"),
             os.path.join(home, ".codex", "archived_sessions")]
    return [r for r in roots if os.path.isdir(r)]


def distinctive(names):
    out = []
    for name in dict.fromkeys(n for n in names if n):
        if len(name) < 5 or GENERIC.match(name):
            continue
        out.append(name)
    return out[:400]


def _forms(name):
    """The name as it can appear in a raw JSON line: plain, escaped once, escaped twice."""
    once = json.dumps(name)[1:-1]
    return {name, once, json.dumps(once)[1:-1]}


class _Unreadable(Exception):
    pass


def _open_lines(path):
    """Yield raw lines. Raises _Unreadable when no zstd decompressor exists."""
    if not path.endswith(".zst"):
        with open(path, "rb") as handle:
            yield from handle
        return
    try:
        from compression import zstd  # Python 3.14+
        with zstd.open(path, "rb") as handle:
            yield from handle
        return
    except ImportError:
        pass
    try:
        import io
        import zstandard
        with open(path, "rb") as raw:
            yield from io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(raw, read_across_frames=True))
        return
    except ImportError:
        pass
    exe = shutil.which("zstd")
    if not exe:
        raise _Unreadable(path)
    proc = subprocess.Popen([exe, "-dc", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    yield from proc.stdout
    proc.stdout.close()
    proc.wait()


def _strings(value):
    """All text inside a tool input, with JSON-in-a-string unpacked."""
    if isinstance(value, str):
        if value[:1] in "{[":
            try:
                return _strings(json.loads(value))
            except ValueError:
                pass
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _calls(record):
    """[(tool name, text the agent wrote)] for one log record; [] if it is not a tool call."""
    out = []
    payload = record.get("payload")
    if record.get("type") == "response_item" and isinstance(payload, dict):  # Codex
        if payload.get("type") in ("function_call", "custom_tool_call", "local_shell_call"):
            body = [payload.get(k) for k in ("arguments", "input", "action")]
            out.append((payload.get("name") or payload["type"], "\n".join(_strings(body))))
    message = record.get("message")
    if record.get("type") == "assistant" and isinstance(message, dict):  # Claude Code
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                out.append((block.get("name") or "tool", "\n".join(_strings(block.get("input")))))
    return out


def _stamp(record):
    try:
        return calendar.timegm(time.strptime(str(record.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def search(names, roots, file_path=None):
    wanted = distinctive(names)
    saved = os.path.getmtime(file_path) if file_path and os.path.isfile(file_path) else None
    result = {"roots": roots, "distinctive_names": len(wanted), "files_scanned": 0, "files_skipped": 0,
              "saved": _fmt(saved), "sessions": []}
    if not wanted:
        result["note"] = "파일에 구별되는 이름이 없어 대조할 수 없다 (기본 이름뿐)."
        return result
    forms = {name: _forms(name) for name in wanted}
    quick = re.compile("|".join(sorted((re.escape(f) for fs in forms.values() for f in fs), key=len, reverse=True)).encode("utf-8"))
    paths = [os.path.join(folder, f) for root in roots for folder, _dirs, files in os.walk(root)
             for f in files if f.endswith((".jsonl", ".jsonl.zst"))]
    paths.sort(key=lambda p: -os.path.getsize(p) if os.path.exists(p) else 0)  # big logs first keeps workers even
    jobs = [(p, forms, quick, saved) for p in paths]
    if len(jobs) >= 50:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
            outcomes = list(pool.map(_try_scan, jobs, chunksize=4))
    else:
        outcomes = [_try_scan(job) for job in jobs]
    result["files_scanned"] = sum(1 for ok, _ in outcomes if ok)
    result["files_skipped"] = len(outcomes) - result["files_scanned"]
    result["sessions"] = [hit for ok, hit in outcomes if ok and hit]
    result["sessions"].sort(key=lambda s: (not s["recent"], -len(s["names"]), s["hours_before_save"] or 0))
    result["sessions"] = result["sessions"][:10]
    return result


def _try_scan(job):
    """(True, hit or None), or (False, None) when the log cannot be read."""
    try:
        return True, _scan(*job)
    except (_Unreadable, OSError, EOFError, RuntimeError, ValueError):
        return False, None
    except Exception as exc:  # zstd error classes differ by library
        if "zst" in (type(exc).__module__ + type(exc).__name__).lower():
            return False, None
        raise


def _fmt(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else None


def _scan(path, forms, quick, saved):
    names, lines, tools = set(), [], collections.Counter()
    first = last = None
    for number, line in enumerate(_open_lines(path), 1):
        if not any(mark in line for mark in CALL_MARKS) or not quick.search(line):
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        ts = _stamp(record) if isinstance(record, dict) else None
        if ts is None or (saved is not None and ts > saved):
            continue  # no time of its own, or written after the file was saved
        for tool, text in _calls(record):
            if not CODE_HINT.search(text):
                continue
            found = [n for n, fs in forms.items() if any(f in text for f in fs)]
            if not found:
                continue
            names.update(found)
            tools[tool] += 1
            lines.append(number)
            first = ts if first is None else min(first, ts)
            last = ts if last is None else max(last, ts)
    if len(names) < 2:
        return None
    gap = (saved - last) / 3600.0 if saved is not None else None
    return {"log": path, "names": sorted(names)[:40], "tools": dict(tools.most_common(5)), "lines": lines[-6:],
            "first_match": _fmt(first), "last_match": _fmt(last),
            "hours_before_save": round(gap, 2) if gap is not None else None,
            "recent": gap is not None and gap <= RECENT_HOURS}


def to_findings(link):
    out = []
    total = max(1, link.get("distinctive_names", 0))
    for s in link.get("sessions", [])[:3]:
        n = len(s["names"])
        if s["recent"]:
            strength = 3 if n >= 3 else 2
            title = "저장 직전의 LLM 세션이 이 파일의 이름이 든 코드를 썼다 (이름 %d/%d개, 저장 %.1f시간 전)" % (
                n, total, s["hours_before_save"])
            caveat = "이 파일이 그 세션의 결과인지는 기록에서 저장 명령과 파일 이름을 확인해야 확정된다."
        else:
            strength = 1
            title = "더 예전 LLM 세션이 같은 이름이 든 코드를 썼다 (이름 %d/%d개)" % (n, total)
            caveat = "저장보다 %d시간 넘게 앞선 기록이다. 이름을 물려받은 이전 버전의 작업일 수 있으므로 이 파일을 만든 세션이라고 적지 않는다." % RECENT_HOURS
        out.append({
            "id": "session.code_with_names", "tier": "session", "strength": strength, "title": title,
            "evidence": ["기록: %s" % s["log"], "줄 번호: %s" % ", ".join(map(str, s["lines"])),
                         "도구 호출: %s" % ", ".join("%s × %d" % kv for kv in s["tools"].items()),
                         "일치한 이름: %s" % ", ".join(s["names"][:8]),
                         "일치 구간 %s ~ %s, 파일 저장 %s" % (s["first_match"], s["last_match"], link.get("saved"))],
            "caveat": caveat})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("roots", nargs="*")
    parser.add_argument("--names", required=True)
    parser.add_argument("--file")
    args = parser.parse_args(argv)
    link = search([n.strip() for n in args.names.split(",")], args.roots or default_roots(), file_path=args.file)
    print(json.dumps(link, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
