# llm-3d-trace

**English** · [한국어](README.ko.md)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25510662.svg)](https://doi.org/10.5281/zenodo.25510662)

An agent skill that inspects Blender (`.blend`), Rhino (`.3dm`) and GLB/glTF files for traces of how they were made: by an LLM working through an MCP server, by a script, or by a text/image-to-3D generator such as Tripo, Meshy, Rodin, Hunyuan3D or TRELLIS.

The agent reads `SKILL.md`, runs `scripts/detect.py`, and explains the result. You can also run the script yourself.

> **This tool does not output "87% AI".** A file usually cannot prove that an LLM made it. An LLM builds a model by calling the same scripting interface a person would, so both leave the same marks. The tool reports what it found, sorted by what each finding can and cannot support.

![Renders of four test scenes with the result under each: a scripted robot rated strong, a hand-like scene with nothing found, a scene that carries MCP add-on traces, and a dense generator-like lump rated moderate](docs/images/test-files.en.png)

*Four synthetic scenes that the test suite builds, rendered in Blender, with what the detector reports for each. None of them is a real figure or a real download from a generator.*

## Contents

- [What it can tell you](#what-it-can-tell-you)
- [Which check fits your situation](#which-check-fits-your-situation)
- [Status: what has been tested](#status-what-has-been-tested)
- [Installation](#installation): [check that it works](#check-that-it-works) · [update and remove](#update-and-remove)
- [Usage](#usage): [command line](#from-the-command-line) · [many files](#checking-many-files-at-once) · [JSON output](#json-output) · [an open scene](#checking-a-scene-that-is-open-in-blender)
- [Example report](#example-report)
- [How to read the result](#how-to-read-the-result): [verdict lines](#verdict-lines) · [wording a conclusion](#wording-a-conclusion)
- [What is checked](#what-is-checked): [Blender](#blender) · [Rhino](#rhino) · [GLB and glTF](#glb-and-gltf) · [generator-like meshes](#generator-like-mesh-rules) · [generator names](#generator-names-it-knows) · [all finding IDs](#all-finding-ids)
- [Matching a file to your own LLM sessions](#matching-a-file-to-your-own-llm-sessions)
- [Safety and privacy](#safety-and-privacy)
- [Limitations](#limitations)
- [How it works](#how-it-works)
- [Adding a new tool](#adding-a-new-tool)
- [Tests](#tests)
- [Troubleshooting](#troubleshooting)
- [Citation](#citation)
- [License](#license)

## What it can tell you

| Question | Can it answer? |
|---|---|
| Was this scene built by code rather than by hand? | Often, for `.blend` files that have not been cleaned up. It is evidence, not proof. |
| Did a known generator write this GLB? | Yes, if the generator's name is still in the metadata. Re-exporting usually removes it. |
| Was the MCP for Blender add-on enabled when this file was saved? | Yes, if its scene properties are still in the file. That does not show the LLM made the content. |
| Did an LLM session on *my* computer make this file? | Often, with `--sessions`, if the log still exists. Confirm the save command in the log. |
| Did an LLM or a person write the script? | No. The file does not contain that information. |
| Is this file human-made? | No. Finding nothing does not mean a person made it. |

## Which check fits your situation

| Situation | What to do | What you can expect |
|---|---|---|
| You received a `.blend` | Install Blender and check the file as it is. | Whether code built the scene, and whether an MCP add-on was enabled at save time. This format has the most checks. |
| You received a `.glb` | Check the file as you got it. Do not save it again from another program first. | A generator name, if one is left in the metadata. If Blender exported the file, ask for the original `.blend`. |
| You received a `.3dm` | Check it with `rhino3dm` available. | The program that wrote the file, and markers from some MCP servers. Finding nothing is common. |
| You only have STL, OBJ, FBX or STEP | Ask for the original `.blend` or `.3dm`. | The verdict is withheld for these formats. |
| The file was made on your computer | Run [`--sessions`](#matching-a-file-to-your-own-llm-sessions) on the original, not on a copy. | The log and line numbers of an LLM session that used the same names |
| You have many files | [Use `--json` and make a table.](#checking-many-files-at-once) | Scores per file, and which files did not get the full check |
| The scene has not been saved yet | [Read the facts from the open Blender.](#checking-a-scene-that-is-open-in-blender) | The same checks as for a saved `.blend`, without the byte search |

## Status: what has been tested

| Item | Result |
|---|---|
| Automated tests | 60 pass (Python 3.12 and 3.14, Blender 5.2.2, macOS) |
| 20 `.blend` files bundled with Blender 5.2.2 | 19 had no script evidence, 1 was rated weak. Most are brush and node files, so they are not a control group for figures or characters. |
| Real `.blend` files known to be built by script | All rated strong. They came from one project, so they are not independent samples. |
| Session matching | Checked on one real file. It ranked the session that made the file first. |
| Rhino | Only with files written by `rhino3dm`. No file saved by Rhino itself has been tested. |
| Hand-made figures; real meshes from generator services | **Not tested** |
| Windows and Linux | **Not tested** |

**The false-positive and detection rates are unknown.** The thresholds for generator-like meshes are rough estimates and have not been calibrated.

## Installation

For Claude Code, clone the repository into your skills folder:

```bash
git clone https://github.com/jongsu-king/llm-3d-trace ~/.claude/skills/llm-3d-trace
```

What you need depends on the file type:

| File | Needed for the full check |
|---|---|
| `.blend` | An installed copy of Blender. It runs in the background without opening a window. |
| `.3dm` | The `rhino3dm` Python package. Rhino itself is not needed. |
| `.glb`, `.gltf` | Python only |

Compressed `.blend` files and compressed Codex logs also need a zstd decompressor: Python 3.14 or later, the `zstandard` package, or the `zstd` command.

The simplest setup is [uv](https://docs.astral.sh/uv/), which fetches both packages when you run the command. Without uv, install them with pip, preferably in a virtual environment:

```bash
python3 -m pip install rhino3dm zstandard
```

Blender is looked up in this order: `--blender`, the `BLENDER` environment variable, `PATH`, then the usual install locations on macOS, Linux and Windows.

For another agent that reads `SKILL.md`, put the folder where that agent looks for skills. Claude Code is the only agent it has been used with so far.

### Check that it works

This needs neither Blender nor Rhino. From the repository folder, build the `.3dm` test files and check one:

```bash
cd ~/.claude/skills/llm-3d-trace
```

```bash
uv run --with rhino3dm python tests/make_fixtures_rhino.py /tmp/trace-demo
```

```bash
uv run --with rhino3dm python scripts/detect.py /tmp/trace-demo/scripted.3dm
```

It works if the verdict (`판정`) contains `직접 흔적 있음` (direct trace present), `저장 방식` (written by a library) and `스크립트 생성 정황 보통` (moderate script evidence), plus a warning about an API key. The key in the file is a made-up test value.

To check the Blender step too, build the `.blend` test files. This is the default path on macOS; change it if Blender is somewhere else.

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tests/make_fixtures_blender.py -- /tmp/trace-demo
```

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py /tmp/trace-demo/scripted_scene.blend
```

It works if the verdict says `스크립트 생성 정황 강함` (strong script evidence).

### Update and remove

```bash
git -C ~/.claude/skills/llm-3d-trace pull
```

To remove it, delete the `~/.claude/skills/llm-3d-trace` folder. The detector creates no settings files elsewhere. Packages that uv downloaded stay in uv's own cache.

## Usage

### Through an agent

Ask in plain words, for example:

- "Was this figure made with AI?"
- "Check whether this .blend was made through Blender MCP."
- "A contractor sent me this Rhino file. Can you look into where it came from?"

The skill instructions and the script's report are written in Korean. The JSON field names and finding IDs are in English, but the titles and explanations inside the JSON are Korean too.

### From the command line

Run these from the repository folder. You can pass several files of different types at once.

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py model.blend part.3dm figure.glb
```

| Option | Meaning |
|---|---|
| `--out DIR` | Also write `<name>.facts.json` (what was read) and `<name>.trace.json` (findings and verdict). Files with the same name overwrite each other, so use separate folders for them. |
| `--json` | Print JSON instead of the Korean report |
| `--sessions [DIR ...]` | Compare names in the file with LLM session logs on this computer. Without a folder, the default Claude Code and Codex locations are used. Put this option after the file names. |
| `--blender PATH` | Blender executable to use |
| `--no-blender` | Skip Blender and only search the file's bytes. The verdict is then withheld. |
| `--facts FILE` | Score a facts file made earlier, for example from an open Blender session |
| `--timeout SEC` | Time limit for the Blender step (default 300) |

The exit status is `0` when every file got a report and `2` when at least one was missing or could not be read. It does not say whether anything was found. **It is also `0` when the verdict was withheld because the Blender step failed or `rhino3dm` was missing.** If you call the detector from another program, check `verdict.complete` in the JSON.

### Checking many files at once

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py models/*.blend models/*.3dm --json > traces.json
```

List only the extensions that exist in the folder. This turns the result into a table:

```bash
python3 -c '
import json
print("file", "complete", "direct", "env", "scripted", "genmesh", "warnings", sep="\t")
for t in json.load(open("traces.json")):
    v = t["verdict"]
    print(t["file"], v["complete"], v["direct"], v["env"], v["scripted_points"], v["genmesh"], len(v["warnings"]), sep="\t")'
```

This is the result for the test files:

| file | complete | direct | env | scripted | genmesh | warnings |
|---|---|---|---|---|---|---|
| `generated_like.blend` | True | 0 | False | 0 | 2 | 0 |
| `hand_like.blend` | True | 0 | False | 0 | 0 | 0 |
| `mcp_env.blend` | True | 3 | True | 0 | 0 | 1 |
| `script_key.blend` | True | 0 | False | 3 | 0 | 1 |
| `scripted_scene.blend` | True | 0 | False | 15 | 0 | 0 |
| `plain.3dm` | True | 0 | False | 0 | 0 | 0 |
| `scripted.3dm` | True | 2 | False | 4 | 0 | 1 |

If `complete` is `False`, a row of zeros means "verdict withheld", not "no traces found". Files that are missing or unreadable are not in the JSON. They only appear as error messages.

### JSON output

`--json` prints an array with one entry per file. The `<name>.trace.json` that `--out` writes has the same content for a single file.

| Field | Contents |
|---|---|
| `file`, `kind` | The path that was checked, and the file type |
| `coverage` | The checks that actually ran (byte search, Blender probe, session log search and so on) |
| `notes` | Checks that could not run, and why |
| `raw` | Result of the byte search: size, compression, and a count for each string. Absent with `--facts`. |
| `sessions` | Only present when session logs were compared: the folders, the number of logs read, and the matching sessions |
| `findings` | List of findings |
| `verdict` | The verdict |

One entry of `findings` looks like this (the text values are in Korean):

```json
{
  "id": "blend.stock_primitives",
  "tier": "scripted",
  "strength": 2,
  "title": "메시 10개 중 9개가 기본 도형의 점·면 개수 그대로다",
  "evidence": [
    "cube: Cube.001",
    "cylinder: Cylinder, Cylinder.001, Cylinder.002, Cylinder.003 외 1개",
    "uv_sphere: Sphere, Sphere.001, Sphere.002"
  ],
  "caveat": "기본 도형을 늘이고 옮겨 조립하는 것은 LLM 스크립트의 전형이지만, 사람이 형태를 잡는 초벌 작업도 같다."
}
```

| Field of `verdict` | Contents |
|---|---|
| `headline` | The verdict lines of the report |
| `session`, `direct`, `genmesh` | Strength (1–3) of the strongest finding in that group, or 0 |
| `env` | `true` if there is an environment finding |
| `scripted_points` | Total points of script evidence |
| `complete` | `true` if the full check ran. `false` means the verdict is withheld. |
| `warnings` | Titles of warnings, such as a stored API key |
| `limits` | The sentences about limits at the end of the report |

### Checking a scene that is open in Blender

If the scene has been saved, check the saved file instead. For an unsaved scene, run this inside Blender, or through a Blender MCP server, with your own absolute paths:

```python
import runpy
runpy.run_path("/path/to/llm-3d-trace/scripts/blend_probe.py",
               init_globals={"PROBE_OUT": "/path/to/facts.json"})
```

Then score the result:

```bash
python3 scripts/detect.py --facts /path/to/facts.json
```

If you do this through MCP, ignore the MCP environment finding, because your own connection causes it. This route has been tested with background Blender, not through a live MCP connection.

## Example report

### A scene built by a script

This is the result for `scripted_scene.blend`, a small robot scene that the test suite builds with a script. It is shortened and translated from the Korean output.

```text
# Provenance check: scripted_scene.blend

Coverage: byte search, Blender probe (5.2.2 LTS)

## Verdict
- Strong evidence of script generation: several different traces point to a scene built by code.

## Script evidence
- [strong] The file contains a script that creates objects in this scene   blend.embedded_script
    - Names found in both: Robot_Antenna, Robot_Body, Robot_Body_Mat, ...
- [strong] Almost all location, rotation and scale values are round (44 of 44)   blend.round_transforms
    - Robot_Eye_L: location [-0.25, -0.5, 3.1], scale [0.1, 0.1, 0.1]
    - Other explanation: typing values in the N panel or using grid snap gives the same numbers.
- [strong] 2 node trees have nodes stacked at (0, 0)   blend.node_overlap
- [moderate] 9 of 10 meshes still have the vertex and face counts of stock primitives   blend.stock_primitives
- [moderate] 1 mesh that is not a primitive has only round vertex coordinates   blend.typed_vertices
- [weak] Numbered names that look like a loop: Robot_Leg_0 ... Robot_Leg_3   blend.indexed_names

## Style (never enough on its own)
- [weak] The script is written in a style common in LLM output   blend.script_style
- [weak] All 10 objects have descriptive names   blend.all_named
```

The right conclusion here is: *"There is strong evidence that code built this scene. The file does not show whether a person or an LLM wrote that code."*

### A GLB that still carries a generator's name

For GLB files the metadata matters most. The tests write very small GLB files to check this. The commands below, run from the repository folder, write one with the generator string that Tripo uses and then check it. Plain Python is enough.

```bash
PYTHONPATH=tests python3 -c '
from test_detect import write_glb
write_glb("tripo_like.glb", {
    "asset": {"version": "2.0", "generator": "https://tripo3d.ai"},
    "nodes": [{"name": "tripo_node_ab12"}]})'
python3 scripts/detect.py tripo_like.glb
```

![The Korean report for tripo_like.glb: the verdict is that a direct trace exists, with one strong finding for the generator name, one moderate finding from the byte search, and the limits of the check](docs/images/report-glb.png)

*The complete report for that file, with its Markdown rendered. It is in Korean, like every report. The file is synthetic: it holds two metadata strings and no geometry, and it was not made by Tripo.*

In English, the main lines say:

| Report line | Translation |
|---|---|
| 직접 흔적 있음 | Direct trace present: the name or marker of a tool or generator is still in the file. |
| [강함] `glb.generator_name` | Strong: the name of a 3D generation service is in the metadata or names (`https://tripo3d.ai`, `tripo_node_ab12`). |
| [보통] `raw.tripo3d.ai` | Moderate: the string `tripo3d.ai` occurs once in the file's bytes. |
| [약함] `glb.writer` | Context: the program that wrote the file, and counts of meshes, triangles, materials and images. |
| 다른 설명 | Other explanation: the program that writes the file fills in `asset.generator`, and exporting again from another program erases it. |

Two more synthetic files show the other outcomes. With `https://github.com/mikedh/trimesh` as the generator and nodes named `world` and `geometry_0`, the verdict is only a *candidate* for a direct trace (names alone match) plus "written by a code library". With `Khronos glTF Blender I/O v4.3.47` and a node named `Chair`, the verdict is "no traces found", which says nothing about who made the chair.

### More examples

Click a title to open it. All of these are synthetic files. The reports are shortened and translated from the Korean output.

<details>
<summary><b>A scene saved while the MCP add-on was enabled</b> (<code>mcp_env.blend</code>)</summary>

```text
## Verdict

- Direct trace present: the name or marker of a tool or generator is still in the file.
- MCP environment trace: an MCP add-on was enabled at save time. This does not prove that an LLM made the content.
- Warning: a value that looks like an API key is stored in the file as plain text

## Direct traces

- [strong] An asset was downloaded and inserted by the MCP add-on (MCP for Blender add-on, Poly Haven import)   blend.mcp_asset
    - object 'rock_moss_set_01'

## Environment

- [strong] The MCP add-on was enabled at save time (MCP for Blender (ahujasid/blender-mcp) add-on)   blend.mcp_env
    - scene 'Scene': blendermcp_server_running

## Warnings

- [strong] A value that looks like an API key is stored in the file as plain text   blend.secret_in_file
    - scene 'Scene': blendermcp_hyper3d_api_key (22 characters, not shown)
```

The right conclusion: *"The MCP add-on was enabled when this file was saved, and the add-on downloaded `rock_moss_set_01` from Poly Haven. The file does not show whether an LLM made the rest of the scene. It contains an API key, so the owner should revoke that key and create a new one."*

</details>

<details>
<summary><b>A Rhino file written by code</b> (<code>scripted.3dm</code>)</summary>

```text
## Verdict

- Direct trace present: the name or marker of a tool or generator is still in the file.
- Writer: a code library wrote this file, not a 3D application. How the shape was made is a separate question.
- Moderate evidence of script generation: the file has traces that code-built scenes leave.
- Warning: a value that looks like an API key is stored in the user text as plain text

- [moderate] User text keys that generation pipelines often use   3dm.generation_keys
    - prompt (8 places: objects 'Column_0', 'Column_1', 'Column_2' and 5 more)
- [moderate] Written directly by the openNURBS library, not by Rhino   3dm.written_by_library
- [moderate] Numbered names that look like a loop (1 group)   3dm.indexed_names
    - Column_0 ... Column_7 (8 objects)
- [weak] 9 of 9 objects have names   3dm.all_named
- [weak] All bounding coordinates are round numbers (37 of 37)   3dm.round_coordinates
```

The right conclusion: *"Code wrote this file, not Rhino, and eight columns carry user text named `prompt`. The next step is to read those values."* Here "direct trace" comes from nothing more than the key name `prompt`, which a person could also have used. Look at which finding caused the verdict line before you repeat it.

</details>

<details>
<summary><b>A file that matches an LLM session on this computer</b> (<code>--sessions</code>)</summary>

This compares `scripted_scene.blend` with two logs that were made up for this example.

```text
Coverage: byte search, Blender probe (5.2.2 LTS), session log search (2 files)

## Verdict

- Linked to a session log: shortly before the save, an LLM session on this computer wrote code with the same names. Finding the save command in the log settles it.
- Strong evidence of script generation: several different traces point to a scene built by code.

## Session logs

- [strong] An LLM session just before the save wrote code with this file's names (4 of 12 names, 0.5 hours before)   session.code_with_names
    - Log: .../logs/recent.jsonl
    - Lines: 2
    - Tool calls: Bash x 1
    - Matched names: Robot_Antenna, Robot_Body, Robot_Eye_L, Robot_Eye_R
- [weak] An older LLM session wrote code with the same names (4 of 12 names)   session.code_with_names
    - Log: .../logs/old.jsonl
```

What to do next: open line 2 of `recent.jsonl` and look for a command that saves `scripted_scene.blend`. If it is there, you can say that this session made the file. `old.jsonl` is ten days older and may belong to an earlier version, so it does not count as evidence.

</details>

## How to read the result

Each finding belongs to one group, and each group supports a different claim.

![Diagram: each group of findings, how it is counted, and what the verdict may say; the bottom line lists what is never said, namely a percentage of AI, made by an LLM, or made by a person](docs/images/evidence-rules.en.png)

*How findings become a verdict. The rules are in `verdict()` in [`scripts/rules.py`](scripts/rules.py).*

| Group (`tier`) | What you can say | What you cannot say |
|---|---|---|
| Session log (`session`) | An LLM session on this computer wrote code using the same names before the file was saved | That this code made the file, until you find the save command in the log |
| Direct trace (`direct`) | A tool's or service's name or marker is in the file | That the whole file came from that tool |
| Environment (`env`) | An MCP add-on was enabled when the file was saved, or an MCP server touched the document | That an LLM made the content |
| Writer (`writer`) | A code library wrote the file, not a 3D application | Whether the shape was made by code or only converted |
| Script evidence (`scripted`) | The scene has marks that code typically leaves | Whether a person or an LLM wrote the code |
| Generator-like mesh (`genmesh`) | The mesh looks like text/image-to-3D output | That it is not a scan or a remeshed sculpt |
| Style (`style`), context (`context`) | Background information | Anything on its own |
| Warning (`warning`) | Something to act on, such as an API key stored in the file | Anything about how the file was made |

**Strength.** Each finding is rated weak (1), moderate (2) or strong (3) within its own group. Every finding with a plausible innocent cause also lists that explanation.

**Script verdict.** The strengths of all script findings are added up, plus one point if there is any style finding. A total of 5 or more is reported as strong, 3–4 as moderate and 1–2 as weak. Style alone never counts. These cut-offs were chosen by hand and are not a probability.

![Bar chart of the 15 points of scripted_scene.blend: 3 each for the stored script, round transforms and stacked nodes, 2 each for primitives and vertex coordinates, 1 for loop-style names and 1 for style](docs/images/script-points.en.png)

*How the example scene above reaches "strong". The dashed lines are the cut-offs at 1, 3 and 5 points.*

**"Verdict withheld" is not "no traces found".** It appears when the full check could not run, for example because Blender or `rhino3dm` was missing. Fix the cause and run it again.

### Verdict lines

The verdict contains one or more of these lines. The report prints them in Korean.

| Line starts with | Meaning | Condition |
|---|---|---|
| `세션 기록과 연결됨` | Linked to a session log | A session within 24 hours before the save matches. |
| `세션 기록 후보` | Session log candidate | Only sessions older than 24 hours match. |
| `직접 흔적 있음` | Direct trace present | There is a direct finding of moderate strength or more. This includes key names such as `prompt` or `seed`, which a person could also use. |
| `직접 흔적 후보` | Direct trace candidate | There are only weak direct findings. The names may match by chance. |
| `MCP 환경 흔적` | MCP environment trace | There is any environment finding. |
| `저장 방식` | Writer | A code library wrote the file. |
| `스크립트 생성 정황 강함`, `보통`, `약함` | Script evidence: strong, moderate, weak | The script points are 5 or more, 3–4, or 1–2. |
| `생성형 메시 정황` | Generator-like mesh | A mesh meets all four [mesh rules](#generator-like-mesh-rules). |
| `생성형 메시 정황 약함` | Generator-like mesh, weak | A mesh meets only three of the four, or meets the rules for `.3dm` or `.glb`. |
| `판단 보류` | Verdict withheld | The full check did not run. Other lines can appear next to it if the byte search found something. |
| `흔적을 찾지 못함` | No traces found | The full check ran and none of the above applies. |

### Wording a conclusion

Before drawing a conclusion, check these points:

1. **Is the evidence about the main object?** An imported sculpt with scripted lights around it shows a scripted render setup, not a scripted sculpt.
2. **Does the listed innocent explanation apply?** CAD users type exact coordinates all the time.
3. **Is there a better source?** The original `.blend`, intermediate saves, a work log, or a conversation with the maker tells you more than any trace.

| Result | Say this | Not this |
|---|---|---|
| Strong script evidence | There is strong evidence that code built this scene. The file does not show who wrote the code. | AI made it. |
| Environment finding only | An MCP add-on was enabled when the file was saved. | It was made through MCP. |
| Generator name in the metadata | The file carries Tripo's marker. | Tripo made the whole file. |
| Generator-like mesh | The mesh looks like the output of a generator. Scans and remeshed sculpts look like this too. | A generator made it. |
| No traces found | This check found no traces. | A person made it. |
| Verdict withheld | The full check could not run, so there is no answer yet. | There are no traces. |

## What is checked

### Blender

| Check | Why it matters | Innocent explanation |
|---|---|---|
| `blendermcp_*` scene properties | The MCP for Blender add-on writes them whenever it runs | Files made by hand also get them while the add-on is enabled |
| `polyhaven_*`, `polypizza_*` properties | The add-on stamps the assets it downloads | The assets themselves come from a library and are not AI-generated |
| Paths to the add-on's temporary folders | An imported or generated model came through the add-on | – |
| Generator names in objects, materials, images and paths | Tripo, Meshy, Rodin, Hunyuan3D, TRELLIS and others | Anyone can type a name; "Rodin" and "trellis" are also ordinary words |
| Python scripts stored in the file | Compared with the names in the scene | It may be an unrelated script |
| Round location, rotation and scale values | Dragging with the mouse leaves values like `1.2385` | Typed values and grid snap |
| Nodes stacked at (0, 0) | `nodes.new()` puts nodes there unless the code moves them | Rare by hand; nodes inside frames are ignored |
| Unmodified primitives | Scripts often assemble cubes, spheres and cylinders | So does ordinary blockout work |
| Names such as `Leg_0`, `Leg_1`, `Leg_2` | Typical of a loop in code; Blender's own duplicates are named `.001` | Someone numbered them by hand |
| Round vertex coordinates on custom meshes | Typical of number lists passed to `from_pydata` | Grid-snapped modeling or CAD imports |
| Dense triangle meshes with fragmented UVs, one material, a square texture and even edge lengths | The usual shape of generator output | Photogrammetry, remeshed sculpts and game assets |

![Left: location and scale values of the scripted scene lie within rounding error of a multiple of 0.001, while most values of the hand-like scene do not. Right: in one material the scripted scene has both nodes at (0, 0) and the hand-like scene has five nodes spread out](docs/images/round-values.en.png)

*Two of these checks on the test scenes. Left: how far each location and scale value is from the nearest 0.001. Blender stores 32-bit numbers, so a typed 0.1 is not exactly 0.1, and the dashed line (2 × 10⁻⁶) allows for that. Right: node positions in one material of each scene. `hand_like.blend` imitates hand work with irregular values. It was not made by hand.*

Code sent through the MCP add-on's `execute_blender_code` is **not** saved in the `.blend`. If the file contains a script, someone or something put it there separately.

### Rhino

| Check | Why it matters |
|---|---|
| User text keys, document strings, layers and materials used by known MCP servers | Some servers mark the document (see the next table) |
| Common pipeline keys such as `prompt`, `seed`, `task_id` | Generation pipelines often store them, but people can too |
| Application name in the file | Shows whether an application such as Rhino or a library such as `rhino3dm` wrote it |
| Words such as Claude, ChatGPT or MCP in the document notes | May be a description someone wrote, so read the context |
| Object names, numbered names, single save, round coordinates | Weak hints that objects were created by code |
| Dense, even, textured triangle meshes | Must have been imported into a NURBS modeler; scans look the same |

The source code of eight Rhino MCP servers was read in December 2026. **Five of them leave no marker**, so finding nothing in a Rhino file is common and means little.

| MCP server | What it leaves in the file |
|---|---|
| SerjoschDuering/rhino-mcp, reer-ide/rhino_mcp | Object user text such as `short_id`, `created_at` and `bbox`. Capturing the viewport also adds `short_id` to objects drawn by a person and leaves an `MCP_Annotations` layer. |
| tanishqbhattad/rhino-mcp | Document strings starting with `ai:`, object tags `ai_provenance` and `ai_session`, materials named `AI_<layer>` |
| jingcheng-chen/rhinomcp, 4kk11/RhinoMCPServer, mcneel/RhinoAI, always-tinkering/rhinoMcpServer, fernandomaytorena/RhinoMCP | No automatic marker |

This comes from reading the code. It has not been checked with files made through these servers in Rhino.

### GLB and glTF

| Source | `asset.generator` | Typical names |
|---|---|---|
| Tripo | `https://tripo3d.ai` | `tripo_node_<uuid>`, `tripo_mesh_<uuid>` |
| Meshy | `libmeshy`, `meshy-scene`, `pygltflib@…` | File name `Meshy_AI_…`, images `base_color`, `metallic_roughness` |
| Hyper3D Rodin | `Khronos glTF Blender I/O …` | Node, mesh and material all named `model`; image `texture_metallic-texture_roughness` |
| TRELLIS and Hunyuan3D-2 (public code) | `https://github.com/mikedh/trimesh` | `world`, `geometry_0` |

These patterns come from public samples and source code: 5 Tripo, 15 Meshy, 7 Rodin, and 2 each for the rest. `trimesh` and `pygltflib` are also used by ordinary conversion scripts, so on their own they only count as "written by a library".

Only the JSON part of a GLB is read. The detector knows the names and the number of triangles, materials and images, but it does not look at vertex positions or texture pixels.

### Generator-like mesh rules

Only meshes with 5,000 faces or more are considered. All thresholds are rough estimates.

| Format | Conditions | Strength |
|---|---|---|
| `.blend` | ① at least 99% triangles<br>② at least 1.6 UV points per vertex (fragmented UVs)<br>③ has UVs, uses at most one material, and the file contains a square image of 1,024 px or more<br>④ coefficient of variation of edge length below 0.5 (even lengths) | Moderate if all four hold, weak if three do |
| `.3dm` | At least 99% triangles, texture coordinates present, edge length variation below 0.5 | Weak if all hold |
| `.glb`, `.gltf` | At most 2 meshes, at most 2 materials, at least 1 image | Weak if all hold. Not counted when a generator name was already found. |

In a `.blend`, a mesh is not counted if an object using it has modifiers or vertex groups, or if the mesh has shape keys.

### Generator names it knows

These names are searched for in names, paths and metadata, ignoring case.

| Kind | Names |
|---|---|
| Generation services and models | Tripo (including TripoSR and TripoSG), Meshy, Hyper3D Rodin, Hunyuan3D, TRELLIS, Luma Genie, Kaedim, Sloyd, CSM (`csm.ai`), 3DAIStudio, SudoAI |
| Research models | Shap-E, Point-E, DreamFusion, DreamGaussian, InstantMesh, Stable Fast 3D (SF3D) |
| Generic labels | `text-to-3d`, `image-to-3d`, `ai-generated`, `generated by ai` |

If only Rodin (including Hyper3D) or TRELLIS matches, the finding is always weak, because the word may mean the sculptor or a garden trellis.

### All finding IDs

Every finding in a report ends with an ID. These tables list when each one appears. Click a format to open its table. Strength 1 is weak, 2 is moderate and 3 is strong.

<details>
<summary><b>Blender</b> (<code>blend.*</code>)</summary>

| ID | Group | Strength | Condition |
|---|---|---|---|
| `blend.mcp_asset` | direct | 3 | A `polyhaven_*` or `polypizza_*` property exists |
| `blend.mcp_temp_path` | direct | 3 | An image, library or text path contains `blendermcp_model_` or `hunyuan_glb_` |
| `blend.generator_name` | direct | 1–2 | A name, path or property value contains a generator name; 1 if every match is also an ordinary word |
| `blend.generator_name_set` | direct | 1–2 | All names of a combination used by one service are present (the file name counts too); 2 for Rodin's object and image names, otherwise 1 |
| `blend.generation_keys` | direct | 2 | A property is named `prompt`, `negative_prompt`, `seed`, `task_id`, `job_id`, `request_id`, `generation_id`, `model_version`, `generated_by`, `generator`, `ai_model` or `llm`, or starts with `mcp` |
| `blend.mcp_env` | env | 3 | A `blendermcp_*` property exists |
| `blend.embedded_script` | scripted | 2–3 | A stored Python script contains code that creates objects; 3 if a string in it matches a name in the scene |
| `blend.round_transforms` | scripted | 1–3 | At least 6 non-default location, rotation and scale values, 90% or more of them round: 2, or 3 with 20 or more values. 70–90% round: 1 |
| `blend.node_overlap` | scripted | 2–3 | A node tree has 2 or more unframed nodes at (0, 0); 3 if there are two such trees or one has 3 or more |
| `blend.typed_vertices` | scripted | 2–3 | A mesh with 8 or more vertices that is not a primitive has 95% or more round coordinates; 3 if there are three such meshes |
| `blend.stock_primitives` | scripted | 1–2 | Of 3 or more meshes, 70% or more are unmodified primitives; 2 if there are 6 or more and 80% are |
| `blend.indexed_names` | scripted | 1–2 | A run of 3 or more names such as `Leg_0`, `Leg_1`, `Leg_2`; 2 if a run has 6 or more, or there are two runs |
| `blend.generated_mesh_shape` | genmesh | 1–2 | See [generator-like mesh rules](#generator-like-mesh-rules) |
| `blend.script_style` | style | 1 | A script that creates objects shows two or more of: clearing the scene first, 3 or more step comments, 15% or more comment lines, 2 or more docstrings, a completion message, emoji |
| `blend.node_round_layout` | style | 1 | A material or world node tree has 4 or more nodes, all at multiples of 10 |
| `blend.all_named` | style | 1 | 5 or more objects and none has a default name |
| `blend.dragged_transforms` | context | 1 | At least 6 values, and 30% or fewer are round |
| `blend.hand_work` | context | 1 | There are armatures, weights, shape keys, multires, grease pencil, actions, or meshes with irregular coordinates |
| `blend.cad_tessellation` | context | 1 | A mesh without UVs and with many long, thin triangles, as exported from CAD |
| `blend.text_block` | context | 1 | A text block that does not create objects |
| `blend.secret_in_file` | warning | 3 | A property with a credential-like name has a value |
| `blend.secret_in_text` | warning | 3 | A value that looks like a key was hidden in a script or other text |

"Round" means at most three decimals for location, scale and vertex coordinates, and at most two decimals in degrees for rotation. The startup camera and light are ignored while they are in their original place. The primitives it recognizes are cube, plane, circle, UV sphere, icosphere, cylinder, cone, torus, grid and monkey.

</details>

<details>
<summary><b>Rhino</b> (<code>3dm.*</code>)</summary>

| ID | Group | Strength | Condition |
|---|---|---|---|
| `3dm.mcp_user_text` | direct | 3 | A key starts with `ai:`, or `created_at` or `bbox` appears in a file that also has `short_id` |
| `3dm.mcp_material` | direct | 2 | A material name starts with `AI_` |
| `3dm.generation_keys` | direct | 2 | One of the key names listed for `blend.generation_keys`, or `created_at` or `bbox` without `short_id` |
| `3dm.notes_mention` | direct | 2 | The document notes mention Claude, ChatGPT, `GPT-4`, OpenAI, Gemini, Copilot, Codex, LLM, MCP, `AI-generated`, `generated by` or `generated with` |
| `3dm.generator_name` | direct | 1–2 | A name, the notes or user text contains a generator name |
| `3dm.generator_name_set` | direct | 1–2 | All names of a combination used by one service are present |
| `3dm.mcp_env` | env | 3 | There is a `short_id` key or an `MCP_Annotations` layer |
| `3dm.written_by_library` | writer | 2 | The application name is empty and openNURBS wrote the file |
| `3dm.indexed_names` | scripted | 1–2 | Same as `blend.indexed_names` |
| `3dm.all_named` | scripted | 1 | 5 or more objects, 80% or more with names |
| `3dm.single_save` | scripted | 1 | A file saved by an application has 8 or more objects but was saved only once (creation time equals last edit time) |
| `3dm.generated_mesh_shape` | genmesh | 1 | See [generator-like mesh rules](#generator-like-mesh-rules) |
| `3dm.round_coordinates` | style | 1 | 12 or more bounding coordinates, 95% or more of them round |
| `3dm.saved_by_app` | context | 1 | Name of the program that saved the file |
| `3dm.user_text_present` | context | 1 | There are user text keys, none of them known |
| `3dm.unnamed` | context | 1 | 5 or more objects, 10% or fewer with names |
| `3dm.hand_work` | context | 1 | There are dimensions, annotations or hatches, named views, groups, blocks, or template default layers |
| `3dm.secret_in_file` | warning | 3 | User text with a credential-like name has a value |
| `3dm.secret_in_text` | warning | 3 | A value that looks like a key was hidden in some text |

</details>

<details>
<summary><b>GLB and glTF</b> (<code>glb.*</code>)</summary>

| ID | Group | Strength | Condition |
|---|---|---|---|
| `glb.generator_name` | direct | 1–3 | A generator name in `asset.generator`: 3. Only in other names or `extras`: 2. Only names that are also ordinary words: 1 |
| `glb.generator_name_set` | direct | 1–2 | Same as `blend.generator_name_set` |
| `glb.written_by_library` | writer | 2 | `asset.generator` contains `trimesh` or `pygltflib` |
| `glb.generated_mesh_shape` | genmesh | 1 | See [generator-like mesh rules](#generator-like-mesh-rules) |
| `glb.writer` | context | 1 | Always present: the value of `asset.generator` and counts of meshes, triangles, materials and images |
| `glb.secret_in_text` | warning | 3 | A value that looks like a key was hidden in some text |

</details>

<details>
<summary><b>All files</b> (<code>raw.*</code>, <code>session.*</code>)</summary>

| ID | Group | Strength | Condition |
|---|---|---|---|
| `raw.tripo3d.ai`, `raw.blendermcp_model`, `raw.hunyuan_glb`, `raw.ai_provenance`, `raw.ai_session` | direct | 2 | That string is in the file's bytes |
| `raw.polyhaven_id`, `raw.polypizza_id` | direct | 2 | The same, but reported only when the full check did not run |
| `raw.blendermcp`, `raw.MCP_Annotations` | env | 2 | The same, but reported only when the full check did not run |
| `raw.import_bpy` | scripted | 2 | The same, but reported only when the full check did not run |
| `raw.generator_name` | direct | 1 | A generator name is in the bytes; reported only when the full check did not run |
| `session.code_with_names` | session | 1–3 | See [matching a file to your own LLM sessions](#matching-a-file-to-your-own-llm-sessions) |

</details>

## Matching a file to your own LLM sessions

If the file was made on your computer, `--sessions` is the most useful check. It is close to the only way to connect a file to an LLM rather than just to code.

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py model.blend --sessions
```

It searches the logs of Claude Code (`~/.claude/projects`) and Codex (`~/.codex/sessions`, `~/.codex/archived_sessions`), both `.jsonl` and `.jsonl.zst`. A match counts only if all of these are true:

- At least two distinctive names from the file appear. Names shorter than 5 characters and generic ones such as `Cube` or `Light` are ignored.
- The names are inside a **tool call**, meaning code the agent wrote. Chat text and tool output do not count, so a session that only inspected the file is not matched.
- The same call contains Blender, Rhino or CAD code.
- The log entry has a timestamp earlier than the file's modification time.

| Last match before the save | Rating |
|---|---|
| Within 24 hours, 3 or more names | Strong |
| Within 24 hours, 2 names | Moderate |
| More than 24 hours | Weak. This is often an earlier version of the model whose names were carried over. |

The report gives the log path and line numbers. Open those lines and look for the command that saved this file before you say "this session made it".

The save time is the file's modification time. If copying or downloading changed it, run the check on the original. For a file you received from someone else, finding no match is expected.

Good to know:

- **Sessions are not compared if the full check did not run**, because the names come from that check. A `주의:` (caution) line near the top of the report then says that the logs were not compared.
- **If your logs are somewhere else**, name the folder, for example `--sessions ~/backup/claude-logs`. The default locations are then skipped.
- **With `--facts` alone**, the modification time of the facts file is used as the save time. If you have the original, pass both: `detect.py model.blend --facts model.blend.facts.json --sessions`
- **The report shows up to 3 sessions.** `sessions` in the JSON holds up to 10.
- **The session that made the file may not rank first.** If it copied an earlier script and changed only a few lines, most names do not appear again in its log.

## Safety and privacy

- **Your files are only read.** The input file is never modified. Output is written only to the folder you give with `--out`.
- **Scripts inside a `.blend` are not run.** Blender starts with factory settings and with automatic script execution disabled.
- **The detector sends nothing over the network.** `uv` does download the two Python packages. If you use the skill through an agent, the agent sees the report, and your agent's own data policy applies.
- **Session logs are private conversations.** They are read only when you pass `--sessions`. The report contains log paths (which include your user name), line numbers, times, tool names and matched names, but no message text.
- **Look at `--out` files before sharing them.** The facts file contains the path of the checked file (which may include your user name), names and paths of objects, materials and images, custom properties, document notes, and the full text of scripts stored in the scene (up to 200,000 characters each). With `--sessions`, the trace file also contains log paths. Values that look like credentials are hidden first, as described below.

### API keys in `.blend` files

If you enter an API key in the MCP for Blender add-on, it can be saved in the `.blend` as plain text. Anyone who gets the file gets the key. The detector warns you when a property or user text whose name looks like a credential has a value, and shows only the length or the location, never the value.

Keys and passwords written inside stored scripts, notes, names or other text are also hidden, both in the report and in the `--out` and `--json` output. They are replaced with a marker such as `<가림: 45자>` ("hidden: 45 characters"), and the report says where they were found. Three kinds of values are hidden:

- Well-known formats, such as keys starting with `sk-`, `ghp_`, `tsk_`, `msy_` or `AKIA`, and private key blocks
- Values given to a credential-like name, such as `API_KEY = "…"`, `--api-key …`, `Bearer …` or `?token=…`
- Long random-looking strings in quotes

**This is pattern matching, so it can miss a key.** A short key with an innocent name, or one put together from several pieces, is not recognized. It can also hide a harmless string. Check the output before sharing it.

Only the output is cleaned. The key is still in the original file. If a key was in a file you have shared, revoke it and create a new one.

## Limitations

- **Traces are easy to remove.** Renaming objects, applying transforms, joining meshes, or exporting through another program removes most of them.
- **Do not use this alone to accuse anyone.** For schoolwork or contract work, treat the result as a reason to ask questions. People who write scripts leave the same traces.
- **Untidy coordinates do not prove hand work.** Scripts that use random numbers or trigonometry also produce them.
- **Jittered copies are missed.** Meshes with identical connectivity and randomly shifted vertices are not detected as script output.
- **STL, OBJ, FBX and STEP are not supported.** The script only searches their bytes and withholds the verdict. STL in particular keeps almost no information about its origin.
- **Very large files are only partly measured.** In a `.blend`, triangle share, UVs and edge lengths are not measured for meshes with more than 2,000,000 faces, so they are never reported as generator-like. A `주의:` (caution) line near the top of the report then gives their names and face counts. In a `.3dm`, only the first 20,000 objects are read in detail, and at most 40,000 faces are sampled per mesh. In a GLB, only the first 5,000 names are used.
- **Rendered images are out of scope.** This checks 3D files, not pictures of them.
- **Tools change.** The markers were checked on 21–22 December 2026 and may stop matching after updates.

[`references/traces.md`](references/traces.md) (Korean) records how each marker was confirmed.

## How it works

```text
.blend     -> Blender in the background -> blend_probe.py -+
.3dm       -> rhino3dm                  -> rhino_probe.py -+-> facts -> rules.py -> findings -> verdict
.glb/.gltf -> JSON part of the file     -> detect.py      -+               ^
all files  -> byte search               -> detect.py      -----------------+
--sessions -> local LLM logs            -> session_link.py -> findings
```

The probes only collect facts and make no judgment. Credentials are hidden (`redact.py`) before the facts are scored or saved. The rules are plain Python that turns facts into findings, so they can be tested without Blender or Rhino.

| Path | Contents |
|---|---|
| `SKILL.md` | Instructions the agent follows (Korean) |
| `scripts/detect.py` | Command-line entry point, byte search, glTF reader, report |
| `scripts/blend_probe.py` | Reads facts inside Blender |
| `scripts/rhino_probe.py` | Reads facts from `.3dm` files |
| `scripts/rules.py` | Detection rules and verdict |
| `scripts/markers.json` | Known tool markers |
| `scripts/redact.py` | Hides keys and passwords in the output |
| `scripts/session_link.py` | Session log matching |
| `references/traces.md` | Evidence for each marker, and known limits (Korean) |
| `tests/` | Automated tests and the scripts that build the test files |
| `docs/images/` | Pictures in the two READMEs |
| `docs/make_figures.py`, `docs/render_fixtures.py` | Redraw those pictures from the test files, except `report-glb.png` |

## Adding a new tool

Most new tools need only an entry in `scripts/markers.json`, with no code change:

| Section | Use it for |
|---|---|
| `generator_terms` | A service name to look for in names, paths and metadata |
| `name_sets` | A combination of fixed names a service always exports |
| `property_prefixes` | Blender properties written by an add-on |
| `path_terms` | Names of temporary folders an add-on uses |
| `suspicious_prop_keys` | Property names shared by many tools, such as `prompt` and `seed` |
| `rhino_user_string_keys`, `rhino_doc_string_prefixes`, `rhino_layer_names`, `rhino_material_names` | Markers left by a Rhino MCP server |
| `gltf_library_writers` | Libraries that write GLB files |
| `raw_byte_markers` | Text to look for when the full check cannot run or cannot read it |

Say how you confirmed the marker in the `verified` field, for example the source file or the number of samples. Set `ambiguous` to `true` for generator names that are also ordinary words. Then run the tests.

For example, this adds the name of a new generation service to `generator_terms`. `NewTool` is made up. The `(?<![a-z])` and `(?![a-z])` around the name keep it from matching inside other words.

```json
{
  "regex": "(?i)(?<![a-z])newtool(?![a-z])",
  "tool": "NewTool",
  "ambiguous": false,
  "verified": "asset.generator in 3 public GLB samples (2027-01)"
}
```

Files with a known origin would help most, especially hand-made figures, unmodified downloads from generator services, and `.3dm` files saved by Rhino. If you can share one, please open an issue. Remove API keys and personal information first.

## Tests

```bash
uv run --with rhino3dm --with zstandard python -m unittest discover -s tests
```

The tests build their own `.blend` and `.3dm` files. Tests that need Blender or `rhino3dm` are skipped if either is missing, so check the skip count before relying on a pass.

To redraw the pictures (this needs Blender, `matplotlib` and Pillow), give the script an empty working folder:

```bash
python docs/make_figures.py /tmp/trace-figures
```

It builds the test scenes again and takes the numbers from the JSON files that `detect.py` and the render step write.

## Troubleshooting

| What you see | Cause and fix |
|---|---|
| `판단 보류` (verdict withheld) | The full check did not run. The line starting with `주의:` (caution) near the top of the report gives the reason, unless you turned the Blender step off with `--no-blender`. |
| `Blender를 찾지 못해 …` | Blender was not found. Pass `--blender PATH` or set the `BLENDER` environment variable. |
| `Blender 프로브 실패: …` | Blender started but the check failed. For a very large file, try a longer `--timeout`. |
| `rhino3dm이 없어 …` | Run it with `uv run --with rhino3dm …`, or install the package. |
| `압축을 풀지 못해 …`, or session logs that could not be read | No zstd decompressor. Add `--with zstandard` or use Python 3.14 or later. |
| `지원하지 않는 확장자다` | The file type is not supported, so only the bytes were searched. |
| Exit status `2` | A file was missing (`파일이 없다: …`) or could not be read (`읽지 못했다: …`). The message gives its name. A damaged GLB ends up here. |
| Exit status `0` but `판단 보류` (verdict withheld) | This is expected. A file that Blender cannot open, such as a damaged `.blend`, still gets a report. See the `주의:` line or `notes` in the JSON. |
| No session findings although you passed `--sessions` | If a `주의:` line says `세션 기록을 대조하지 않았다` (session logs were not compared), the full check did not run. Otherwise, no log matched. |
| `메시 …개는 면이 너무 많아 …` | The file has meshes with more than 2,000,000 faces. They were not checked for being generator-like. |
| `파일에 구별되는 이름이 없어 …` | The names are defaults such as `Cube`, or too short to compare with session logs. |
| A different Blender runs than the one given with `--blender` | If there is no file at that path, the next candidate is used. Check the path. On macOS, give `Contents/MacOS/Blender` inside `Blender.app`, not the app itself. |
| Results are missing from the `--out` folder | Files with the same name overwrote each other. Use separate folders. |

If a result looks wrong, please [open an issue](https://github.com/jongsu-king/llm-3d-trace/issues) with the finding ID, such as `blend.round_transforms`, and how the file was really made. Remove API keys and personal information before you attach anything.

## Citation

If you use this software, please cite it:

> Lim, J. (2026). *llm-3d-trace: looking for LLM, MCP, script and AI-generator traces in 3D files* (v0.1.0). Zenodo. https://doi.org/10.5281/zenodo.25510663

- All versions (always resolves to the latest): [10.5281/zenodo.25510662](https://doi.org/10.5281/zenodo.25510662)
- Version 0.1.0: [10.5281/zenodo.25510663](https://doi.org/10.5281/zenodo.25510663)
- Machine-readable metadata: [`CITATION.cff`](CITATION.cff)

## License

[MIT](LICENSE)
