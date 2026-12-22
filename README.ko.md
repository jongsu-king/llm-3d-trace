# llm-3d-trace

[English](README.md) · **한국어**

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25510662.svg)](https://doi.org/10.5281/zenodo.25510662)

Blender(`.blend`), Rhino(`.3dm`), GLB/glTF 파일이 어떻게 만들어졌는지 흔적을 찾는 에이전트 스킬이다. LLM이 MCP 서버로 만들었는지, 스크립트로 만들었는지, Tripo·Meshy·Rodin·Hunyuan3D·TRELLIS 같은 텍스트/이미지→3D 생성기로 만들었는지를 본다.

에이전트가 `SKILL.md`를 읽고 `scripts/detect.py`를 실행한 뒤 결과를 설명한다. 스크립트를 직접 실행할 수도 있다.

> **"AI 87%" 같은 숫자는 내지 않는다.** 파일만으로는 대개 LLM이 만들었다고 증명할 수 없다. LLM도 사람과 똑같은 스크립트 기능을 불러 모델을 만들기 때문에 같은 흔적이 남는다. 이 도구는 찾은 근거를, 그 근거로 말할 수 있는 것과 없는 것에 따라 나눠 보고한다.

![시험 장면 네 개의 렌더와 검사 결과: 스크립트로 만든 로봇은 강함, 손 작업을 흉내 낸 장면은 흔적 없음, MCP 애드온 흔적이 든 장면, 촘촘한 생성형 메시 덩어리는 보통](docs/images/test-files.ko.png)

*자동 시험이 만드는 합성 장면 네 개를 Blender로 렌더하고, 검사 결과를 아래에 적었다. 실제 피규어나 생성 서비스에서 받은 파일은 없다.*

## 목차

- [알 수 있는 것과 없는 것](#알-수-있는-것과-없는-것)
- [상황별 안내](#상황별-안내)
- [시험한 범위](#시험한-범위)
- [설치](#설치): [설치 확인](#설치-확인) · [업데이트와 삭제](#업데이트와-삭제)
- [사용](#사용): [명령줄](#명령줄에서-실행) · [여러 파일](#여러-파일을-한-번에-검사) · [JSON 결과](#json-결과) · [열려 있는 장면](#blender에-열려-있는-장면-검사)
- [예시 보고서](#예시-보고서)
- [결과 읽는 법](#결과-읽는-법): [판정 문장](#판정-문장) · [결론 쓰는 법](#결론-쓰는-법)
- [검사 항목](#검사-항목): [Blender](#blender) · [Rhino](#rhino) · [GLB와 glTF](#glb와-gltf) · [생성형 메시 기준](#생성형-메시-기준) · [알아보는 생성기 이름](#알아보는-생성기-이름) · [항목 ID 전체 목록](#항목-id-전체-목록)
- [내 LLM 세션 기록과 대조](#내-llm-세션-기록과-대조)
- [안전과 개인 정보](#안전과-개인-정보)
- [한계](#한계)
- [작동 방식](#작동-방식)
- [새 도구 추가](#새-도구-추가)
- [시험](#시험)
- [문제 해결](#문제-해결)
- [인용](#인용)
- [라이선스](#라이선스)

## 알 수 있는 것과 없는 것

| 질문 | 답할 수 있나 |
|---|---|
| 손이 아니라 코드로 만든 장면인가? | 정리하지 않은 `.blend`라면 알 수 있을 때가 많다. 증명이 아니라 정황이다. |
| 알려진 생성기가 쓴 GLB인가? | 메타데이터에 생성기 이름이 남아 있으면 알 수 있다. 다시 내보내면 대개 사라진다. |
| 저장할 때 MCP for Blender 애드온이 켜져 있었나? | 장면 속성이 남아 있으면 알 수 있다. LLM이 내용을 만들었다는 뜻은 아니다. |
| *내* 컴퓨터의 LLM 세션이 만들었나? | 기록이 남아 있으면 `--sessions`로 찾을 수 있을 때가 많다. 기록에서 저장 명령을 확인해야 한다. |
| 스크립트를 LLM이 썼나, 사람이 썼나? | 알 수 없다. 파일에 그 정보가 없다. |
| 사람이 만든 파일인가? | 알 수 없다. 흔적이 안 나왔다고 사람이 만든 것은 아니다. |

## 상황별 안내

| 상황 | 할 일 | 기대할 수 있는 것 |
|---|---|---|
| `.blend`를 받았다 | Blender를 설치하고 받은 파일을 그대로 검사한다. | 코드로 만든 장면인지, 저장할 때 MCP 애드온이 켜져 있었는지. 검사 항목이 가장 많은 형식이다. |
| `.glb`를 받았다 | 다른 프로그램에서 다시 저장하지 말고 받은 파일을 그대로 검사한다. | 메타데이터에 남은 생성기 이름. Blender에서 내보낸 파일이라고 나오면 원본 `.blend`를 요청한다. |
| `.3dm`을 받았다 | `rhino3dm`을 갖추고 검사한다. | 파일을 쓴 프로그램, 일부 MCP 서버의 표식. 아무것도 안 나오는 일이 흔하다. |
| STL, OBJ, FBX, STEP만 받았다 | 원본 `.blend`나 `.3dm`을 요청한다. | 이 형식만으로는 판단을 보류한다. |
| 내 컴퓨터에서 만든 파일이다 | 복사본이 아닌 원본에 [`--sessions`](#내-llm-세션-기록과-대조)를 붙인다. | 같은 이름을 쓴 LLM 세션의 기록 위치와 줄 번호 |
| 파일이 많다 | [`--json`으로 받아 표로 정리한다.](#여러-파일을-한-번에-검사) | 파일별 점수와, 본 검사를 하지 못한 파일 |
| 아직 저장하지 않은 장면이다 | [열려 있는 Blender에서 사실을 뽑는다.](#blender에-열려-있는-장면-검사) | 저장한 `.blend`와 같은 항목. 바이트 검색만 빠진다. |

## 시험한 범위

| 항목 | 결과 |
|---|---|
| 자동 시험 | 60개 통과(Python 3.12, 3.14, Blender 5.2.2, macOS) |
| Blender 5.2.2에 들어 있는 `.blend` 20개 | 19개는 스크립트 정황 없음, 1개는 약함. 대부분 브러시와 노드 파일이라 피규어나 캐릭터의 대조군은 아니다. |
| 스크립트로 만든 것이 확실한 실제 `.blend` | 모두 강함. 한 작업에서 나온 파일들이라 서로 독립된 표본이 아니다. |
| 세션 기록 대조 | 실제 파일 하나로 확인. 그 파일을 만든 세션이 1순위로 나왔다. |
| Rhino | `rhino3dm`으로 만든 파일만 확인. Rhino가 직접 저장한 파일은 시험하지 않았다. |
| 손으로 만든 피규어, 생성 서비스의 실제 메시 | **시험하지 않음** |
| Windows, Linux | **시험하지 않음** |

**오탐률과 검출률은 모른다.** 생성형 메시를 가려내는 기준값은 어림값이고, 실제 자료로 보정하지 않았다.

## 설치

Claude Code에서는 스킬 폴더에 내려받는다.

```bash
git clone https://github.com/jongsu-king/llm-3d-trace ~/.claude/skills/llm-3d-trace
```

필요한 것은 파일 종류마다 다르다.

| 파일 | 본 검사에 필요한 것 |
|---|---|
| `.blend` | 설치된 Blender. 창을 띄우지 않고 뒤에서 실행한다. |
| `.3dm` | Python 패키지 `rhino3dm`. Rhino는 없어도 된다. |
| `.glb`, `.gltf` | Python만 있으면 된다. |

압축된 `.blend`와 압축된 Codex 기록을 읽으려면 zstd를 풀 수 있어야 한다. Python 3.14 이상, `zstandard` 패키지, `zstd` 명령 중 하나면 된다.

[uv](https://docs.astral.sh/uv/)를 쓰는 것이 가장 간단하다. 실행할 때 두 패키지를 알아서 받는다. uv가 없으면 pip으로 설치한다. 가상 환경에 설치하는 편이 좋다.

```bash
python3 -m pip install rhino3dm zstandard
```

Blender는 `--blender`, 환경 변수 `BLENDER`, `PATH`, macOS·Linux·Windows의 일반 설치 위치 순서로 찾는다.

`SKILL.md`를 읽는 다른 에이전트라면 그 에이전트의 스킬 폴더에 넣는다. 지금까지 써 본 에이전트는 Claude Code뿐이다.

### 설치 확인

Blender와 Rhino가 없어도 할 수 있다. 저장소 폴더에서 시험용 `.3dm` 파일을 만들고 검사한다.

```bash
cd ~/.claude/skills/llm-3d-trace
```

```bash
uv run --with rhino3dm python tests/make_fixtures_rhino.py /tmp/trace-demo
```

```bash
uv run --with rhino3dm python scripts/detect.py /tmp/trace-demo/scripted.3dm
```

판정에 `직접 흔적 있음`, `저장 방식`, `스크립트 생성 정황 보통`이 나오고 API 키 주의가 붙으면 정상이다. 파일에 든 키는 시험용 가짜다.

Blender 검사까지 확인하려면 시험용 `.blend`도 만든다. 아래는 macOS의 기본 설치 경로다. 다른 곳에 설치했다면 바꾼다.

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tests/make_fixtures_blender.py -- /tmp/trace-demo
```

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py /tmp/trace-demo/scripted_scene.blend
```

`스크립트 생성 정황 강함`이 나오면 정상이다.

### 업데이트와 삭제

```bash
git -C ~/.claude/skills/llm-3d-trace pull
```

지우려면 `~/.claude/skills/llm-3d-trace` 폴더를 삭제한다. 검사기는 다른 곳에 설정 파일을 만들지 않는다. uv가 받은 패키지는 uv 캐시에 남는다.

## 사용

### 에이전트에게 시키기

평소 말로 물으면 된다.

- "이 피규어 AI로 만든 거야?"
- "이 blend 파일 블렌더 MCP로 만든 건지 확인해줘"
- "외주로 받은 라이노 파일 출처 좀 봐줘"

스킬 지침과 보고서는 한국어다. JSON의 필드 이름과 항목 ID는 영어지만, 그 안의 제목과 설명은 한국어다.

### 명령줄에서 실행

저장소 폴더에서 실행한다. 종류가 다른 파일을 한 번에 여러 개 줄 수 있다.

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py model.blend part.3dm figure.glb
```

| 옵션 | 뜻 |
|---|---|
| `--out 폴더` | `<이름>.facts.json`(읽은 사실)과 `<이름>.trace.json`(항목과 판정)도 저장한다. 파일 이름이 같으면 서로 덮어쓰므로 폴더를 나눈다. |
| `--json` | 한국어 보고서 대신 JSON을 출력한다. |
| `--sessions [폴더 ...]` | 파일 속 이름을 이 컴퓨터의 LLM 세션 기록과 대조한다. 폴더를 주지 않으면 Claude Code와 Codex의 기본 위치를 본다. 파일 이름 뒤에 쓴다. |
| `--blender 경로` | 사용할 Blender 실행 파일 |
| `--no-blender` | Blender 없이 파일의 바이트만 검색한다. 이때는 판단을 보류한다. |
| `--facts 파일` | 미리 만든 facts 파일로 판정한다. 열려 있는 Blender에서 뽑은 파일 등에 쓴다. |
| `--timeout 초` | Blender 단계의 제한 시간(기본 300) |

종료 코드는 모든 파일의 보고서를 냈으면 `0`, 없거나 읽지 못한 파일이 하나라도 있으면 `2`다. 흔적을 찾았는지는 종료 코드로 알 수 없다. **Blender 단계가 실패했거나 `rhino3dm`이 없어 판단을 보류한 파일도 `0`이다.** 다른 프로그램에서 부를 때는 JSON의 `verdict.complete`를 확인한다.

### 여러 파일을 한 번에 검사

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py models/*.blend models/*.3dm --json > traces.json
```

폴더에 있는 확장자만 적는다. 결과를 표로 바꾸려면 이렇게 한다.

```bash
python3 -c '
import json
print("file", "complete", "direct", "env", "scripted", "genmesh", "warnings", sep="\t")
for t in json.load(open("traces.json")):
    v = t["verdict"]
    print(t["file"], v["complete"], v["direct"], v["env"], v["scripted_points"], v["genmesh"], len(v["warnings"]), sep="\t")'
```

시험 파일로 돌린 결과다.

| file | complete | direct | env | scripted | genmesh | warnings |
|---|---|---|---|---|---|---|
| `generated_like.blend` | True | 0 | False | 0 | 2 | 0 |
| `hand_like.blend` | True | 0 | False | 0 | 0 | 0 |
| `mcp_env.blend` | True | 3 | True | 0 | 0 | 1 |
| `script_key.blend` | True | 0 | False | 3 | 0 | 1 |
| `scripted_scene.blend` | True | 0 | False | 15 | 0 | 0 |
| `plain.3dm` | True | 0 | False | 0 | 0 | 0 |
| `scripted.3dm` | True | 2 | False | 4 | 0 | 1 |

`complete`가 `False`인 파일은 0점이어도 "흔적 없음"이 아니라 "판단 보류"다. 없거나 읽지 못한 파일은 JSON에 들어가지 않고 오류 메시지로만 나온다.

### JSON 결과

`--json`은 파일마다 하나씩 담은 배열을 출력한다. `--out`이 쓰는 `<이름>.trace.json`은 같은 내용을 파일 하나씩 담는다.

| 필드 | 내용 |
|---|---|
| `file`, `kind` | 검사한 경로와 파일 종류 |
| `coverage` | 실제로 한 검사(바이트 검색, Blender 프로브, 세션 기록 검색 등) |
| `notes` | 하지 못한 검사와 그 이유 |
| `raw` | 바이트 검색 결과: 크기, 압축 방식, 찾은 문자열의 개수. `--facts`로 판정하면 없다. |
| `sessions` | 세션 기록을 대조했을 때만 있다. 찾은 폴더, 읽은 기록 수, 일치한 세션 |
| `findings` | 찾은 항목의 목록 |
| `verdict` | 판정 |

`findings`의 항목 하나는 이렇게 생겼다.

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

| `verdict`의 필드 | 내용 |
|---|---|
| `headline` | 보고서의 판정 문장 |
| `session`, `direct`, `genmesh` | 그 묶음에서 가장 센 항목의 세기(1–3). 없으면 0 |
| `env` | 환경 흔적이 있으면 `true` |
| `scripted_points` | 스크립트 정황 점수의 합 |
| `complete` | 본 검사를 했으면 `true`. `false`면 판단 보류 |
| `warnings` | API 키 같은 주의 항목의 제목 |
| `limits` | 보고서 끝에 붙는 한계 문장 |

### Blender에 열려 있는 장면 검사

저장한 장면이면 저장된 파일을 검사하는 편이 낫다. 저장하지 않은 장면이면 Blender 안에서, 또는 Blender MCP 서버로 아래 코드를 실행한다. 경로는 자기 컴퓨터의 절대 경로로 바꾼다.

```python
import runpy
runpy.run_path("/path/to/llm-3d-trace/scripts/blend_probe.py",
               init_globals={"PROBE_OUT": "/path/to/facts.json"})
```

나온 파일로 판정한다.

```bash
python3 scripts/detect.py --facts /path/to/facts.json
```

MCP로 실행했다면 MCP 환경 흔적은 무시한다. 지금 연결 때문에 생긴 것이다. 이 방식은 창 없이 실행한 Blender로만 시험했고, 실제 MCP 연결로는 시험하지 않았다.

## 예시 보고서

### 스크립트로 만든 장면

자동 시험이 스크립트로 만드는 작은 로봇 장면 `scripted_scene.blend`를 검사한 결과다. 실제 출력에서 일부를 줄였다.

```text
# 출처 흔적 검사: scripted_scene.blend

검사 범위: 바이트 검색, Blender 프로브 (5.2.2 LTS)

## 판정

- 스크립트 생성 정황 강함: 서로 다른 흔적 여러 개가 코드로 만든 장면을 가리킨다.

## 스크립트 생성 정황 (코드로 만든 장면의 흔적)

- [강함] 파일 안에 이 장면의 객체를 만드는 스크립트가 들어 있다 (build_robot.py)  `blend.embedded_script`
    - 스크립트 속 이름과 일치하는 데이터: Robot_Antenna, Robot_Body, Robot_Body_Mat, …
- [강함] 위치·회전·크기 값이 거의 전부 딱 떨어지는 숫자다 (44개 중 44개)  `blend.round_transforms`
    - Robot_Eye_L: 위치 [-0.25, -0.5, 3.1], 크기 [0.1, 0.1, 0.1]
    - 다른 설명: 마우스로 옮기면 1.2385 같은 값이 남는다. 다만 N 패널에 숫자를 직접 치거나 격자 스냅을 쓰는 사람도 같은 값을 만든다.
- [강함] 노드 여러 개가 (0, 0)에 겹쳐 쌓인 노드 트리가 2개 있다  `blend.node_overlap`
- [보통] 메시 10개 중 9개가 기본 도형의 점·면 개수 그대로다  `blend.stock_primitives`
- [보통] 꼭짓점 좌표가 전부 딱 떨어지는 메시가 1개 있다 (기본 도형 아님)  `blend.typed_vertices`
- [약함] 반복문으로 붙인 듯한 번호 이름이 있다 (1묶음)  `blend.indexed_names`

## 문체·습관 (단독으로는 판정에 쓰지 않음)

- [약함] 스크립트 문체가 LLM 출력에서 흔한 형태다 (build_robot.py)  `blend.script_style`
- [약함] 객체 10개 전부에 설명하는 이름이 붙어 있다 (기본 이름 0개)  `blend.all_named`
```

여기서 맞는 결론은 *"코드로 만든 장면이라는 근거는 강하지만, 그 코드를 사람이 썼는지 LLM이 썼는지는 이 파일로 알 수 없다"*이다.

### 생성기 이름이 남아 있는 GLB

GLB에서는 메타데이터가 가장 중요하다. 자동 시험은 이를 확인하려고 아주 작은 GLB 파일을 만든다. 아래 명령을 저장소 폴더에서 실행하면 Tripo가 쓰는 생성기 문자열을 넣은 파일을 만들고 검사한다. Python만 있으면 된다.

```bash
PYTHONPATH=tests python3 -c '
from test_detect import write_glb
write_glb("tripo_like.glb", {
    "asset": {"version": "2.0", "generator": "https://tripo3d.ai"},
    "nodes": [{"name": "tripo_node_ab12"}]})'
python3 scripts/detect.py tripo_like.glb
```

![tripo_like.glb의 보고서: 판정은 직접 흔적 있음이고, 생성기 이름이 강함, 바이트 검색이 보통으로 나오며, 끝에 검사의 한계가 적혀 있다](docs/images/report-glb.png)

*이 파일의 보고서 전체를 마크다운으로 표시한 모습이다. 합성 파일이라 메타데이터 문자열 두 개만 있고 형상은 없다. Tripo로 만든 파일이 아니다.*

주요 줄의 뜻은 이렇다.

| 보고서의 줄 | 뜻 |
|---|---|
| 직접 흔적 있음 | 도구나 생성기의 이름·표식이 파일 안에 남아 있다. |
| [강함] `glb.generator_name` | 3D 생성 서비스의 이름이 메타데이터나 이름에 있다(`https://tripo3d.ai`, `tripo_node_ab12`). |
| [보통] `raw.tripo3d.ai` | 파일의 바이트에 `tripo3d.ai`라는 문자열이 한 번 나온다. |
| [약함] `glb.writer` | 참고 정보. 파일을 쓴 프로그램과 메시·삼각형·재질·이미지 개수다. |
| 다른 설명 | `asset.generator`는 파일을 쓴 프로그램이 적는 값이라, 다른 프로그램에서 다시 내보내면 사라진다. |

합성 파일 두 개를 더 검사하면 다른 결과를 볼 수 있다. 생성기가 `https://github.com/mikedh/trimesh`이고 노드 이름이 `world`, `geometry_0`이면 이름만 일치하므로 직접 흔적 *후보*로 나오고, "코드 라이브러리가 쓴 파일"이라는 판정이 붙는다. 생성기가 `Khronos glTF Blender I/O v4.3.47`이고 노드 이름이 `Chair`이면 "흔적을 찾지 못함"이다. 이 의자를 누가 만들었는지는 알 수 없다.

### 그 밖의 예시

제목을 누르면 펼쳐진다. 모두 합성 파일이고, 실제 출력에서 일부를 줄였다.

<details>
<summary><b>MCP 애드온을 켜 둔 Blender에서 저장한 장면</b> (<code>mcp_env.blend</code>)</summary>

```text
## 판정

- 직접 흔적 있음: 도구나 생성기의 이름·표식이 파일 안에 남아 있다.
- MCP 환경 흔적: 저장 당시 MCP 애드온이 켜져 있었다. 내용을 LLM이 만들었다는 증거는 아니다.
- 주의: API 키로 보이는 값이 파일에 평문으로 들어 있다

## 직접 흔적 (도구·생성기의 이름이나 표식)

- [강함] MCP 애드온이 내려받아 넣은 에셋이 있다 (MCP for Blender add-on, Poly Haven import)  `blend.mcp_asset`
    - object 'rock_moss_set_01'

## 환경 흔적 (저장 당시 설치·실행돼 있던 것)

- [강함] 저장할 때 MCP 애드온이 켜져 있었다 (MCP for Blender (ahujasid/blender-mcp) add-on)  `blend.mcp_env`
    - scene 'Scene': blendermcp_server_running

## 주의

- [강함] API 키로 보이는 값이 파일에 평문으로 들어 있다  `blend.secret_in_file`
    - scene 'Scene': blendermcp_hyper3d_api_key (값 22자, 표시하지 않음)
```

맞는 결론: *"저장할 때 MCP 애드온이 켜져 있었고, `rock_moss_set_01`은 애드온이 Poly Haven에서 내려받은 에셋이다. 나머지 장면을 LLM이 만들었는지는 알 수 없다. 파일에 API 키가 들어 있으니, 키 주인은 그 키를 폐기하고 새로 발급받아야 한다."*

</details>

<details>
<summary><b>코드로 쓴 Rhino 파일</b> (<code>scripted.3dm</code>)</summary>

```text
## 판정

- 직접 흔적 있음: 도구나 생성기의 이름·표식이 파일 안에 남아 있다.
- 저장 방식: 3D 프로그램이 아니라 코드 라이브러리가 쓴 파일이다. 형상을 어떻게 만들었는지는 별개다.
- 스크립트 생성 정황 보통: 코드로 만든 장면에서 나오는 흔적이 있다.
- 주의: API 키로 보이는 값이 사용자 텍스트에 평문으로 들어 있다

- [보통] 생성 파이프라인이 흔히 쓰는 사용자 텍스트 키가 있다  `3dm.generation_keys`
    - prompt (8곳: 객체 'Column_0', 객체 'Column_1', 객체 'Column_2' 외 5개)
- [보통] Rhino가 아니라 openNURBS 라이브러리가 직접 쓴 파일이다  `3dm.written_by_library`
- [보통] 반복문으로 붙인 듯한 번호 이름이 있다 (1묶음)  `3dm.indexed_names`
    - Column_0 … Column_7 (8개)
- [약함] 객체 9개 중 9개에 이름이 붙어 있다  `3dm.all_named`
- [약함] 객체 경계 좌표가 전부 딱 떨어지는 숫자다 (37개 중 37개)  `3dm.round_coordinates`
```

맞는 결론: *"Rhino가 아니라 코드가 쓴 파일이고, 기둥 8개에 `prompt`라는 사용자 텍스트가 있다. 다음으로 그 값을 읽어 본다."* 여기서 "직접 흔적"은 `prompt`라는 키 이름 하나에서 나왔다. 사람이 붙일 수도 있는 이름이므로, 판정 문장만 옮기지 말고 어떤 항목인지 확인한다.

</details>

<details>
<summary><b>이 컴퓨터의 LLM 세션과 일치한 파일</b> (<code>--sessions</code>)</summary>

`scripted_scene.blend`를 이 예시를 위해 지어낸 기록 두 개와 대조한 결과다.

```text
검사 범위: 바이트 검색, Blender 프로브 (5.2.2 LTS), 세션 기록 검색 (2개 파일)

## 판정

- 세션 기록과 연결됨: 파일 저장 직전에 이 컴퓨터의 LLM 세션이 같은 이름이 든 코드를 썼다. 기록에서 저장 명령을 확인하면 확정된다.
- 스크립트 생성 정황 강함: 서로 다른 흔적 여러 개가 코드로 만든 장면을 가리킨다.

## 세션 기록 (이 컴퓨터의 LLM 대화 기록과 대조)

- [강함] 저장 직전의 LLM 세션이 이 파일의 이름이 든 코드를 썼다 (이름 4/12개, 저장 0.5시간 전)  `session.code_with_names`
    - 기록: …/logs/recent.jsonl
    - 줄 번호: 2
    - 도구 호출: Bash × 1
    - 일치한 이름: Robot_Antenna, Robot_Body, Robot_Eye_L, Robot_Eye_R
- [약함] 더 예전 LLM 세션이 같은 이름이 든 코드를 썼다 (이름 4/12개)  `session.code_with_names`
    - 기록: …/logs/old.jsonl
```

다음에 할 일: `recent.jsonl`의 2번째 줄을 열어 `scripted_scene.blend`로 저장하는 명령이 있는지 본다. 있으면 그 세션이 만든 파일이라고 말할 수 있다. `old.jsonl`은 열흘 전 기록이라 이전 버전의 작업일 수 있으므로 근거로 쓰지 않는다.

</details>

## 결과 읽는 법

찾은 항목은 묶음으로 나뉘고, 묶음마다 말할 수 있는 것이 다르다.

![항목 묶음마다 세는 방법과 판정에서 말할 수 있는 것을 이은 그림. 맨 아래에는 판정에 절대 나오지 않는 말인 AI 몇 퍼센트, LLM이 만들었다, 사람이 만들었다가 적혀 있다](docs/images/evidence-rules.ko.png)

*항목이 판정이 되는 과정. 규칙은 [`scripts/rules.py`](scripts/rules.py)의 `verdict()`에 있다.*

| 묶음(`tier`) | 말할 수 있는 것 | 말할 수 없는 것 |
|---|---|---|
| 세션 기록(`session`) | 파일을 저장하기 전에 이 컴퓨터의 LLM 세션이 같은 이름을 쓰는 코드를 썼다 | 기록에서 저장 명령을 찾기 전에는, 그 코드가 이 파일을 만들었는지 |
| 직접 흔적(`direct`) | 도구나 서비스의 이름·표식이 파일 안에 있다 | 파일 전체를 그 도구로 만들었는지 |
| 환경 흔적(`env`) | 저장할 때 MCP 애드온이 켜져 있었거나, MCP 서버가 문서에 손댔다 | 내용을 LLM이 만들었는지 |
| 저장 방식(`writer`) | 3D 프로그램이 아니라 코드 라이브러리가 파일을 썼다 | 형상을 코드로 만들었는지, 변환만 했는지 |
| 스크립트 정황(`scripted`) | 코드로 만들 때 흔히 남는 흔적이 있다 | 그 코드를 사람이 썼는지 LLM이 썼는지 |
| 생성형 메시 정황(`genmesh`) | 텍스트/이미지→3D 출력과 형태가 비슷하다 | 스캔이나 리메시한 조각이 아니라는 것 |
| 문체(`style`), 참고(`context`) | 배경 정보 | 이것만으로는 아무것도 |
| 주의(`warning`) | 파일에 든 API 키처럼 조치가 필요한 것 | 파일을 어떻게 만들었는지 |

**세기.** 항목마다 묶음 안에서 약함(1), 보통(2), 강함(3)을 매긴다. 다른 이유로도 생길 수 있는 흔적이면 "다른 설명"을 함께 적는다.

**스크립트 판정.** 스크립트 정황 항목의 세기를 모두 더하고, 문체 항목이 하나라도 있으면 1점을 더한다. 합이 5 이상이면 강함, 3–4면 보통, 1–2면 약함이다. 문체만으로는 점수가 되지 않는다. 이 기준은 직접 정한 값이고 확률이 아니다.

![scripted_scene.blend의 15점 막대그림: 저장된 스크립트, 딱 떨어지는 변환값, 겹친 노드가 3점씩, 기본 도형과 꼭짓점 좌표가 2점씩, 번호 이름 1점, 문체 1점](docs/images/script-points.ko.png)

*위 예시 장면이 "강함"이 되는 과정. 점선은 1점, 3점, 5점 기준이다.*

**"판단 보류"는 "흔적 없음"이 아니다.** Blender나 `rhino3dm`이 없는 경우처럼 본 검사를 하지 못했을 때 나온다. 원인을 고치고 다시 실행한다.

### 판정 문장

보고서의 판정에는 아래 문장이 조건에 따라 하나 이상 나온다.

| 문장의 시작 | 나오는 조건 |
|---|---|
| `세션 기록과 연결됨` | 저장 전 24시간 안의 세션이 일치한다. |
| `세션 기록 후보` | 24시간보다 오래된 세션만 일치한다. |
| `직접 흔적 있음` | 보통 이상인 직접 흔적이 있다. `prompt`, `seed`처럼 사람이 붙일 수도 있는 키 이름도 여기에 든다. |
| `직접 흔적 후보` | 약한 직접 흔적만 있다. 이름이 우연히 같을 수 있다. |
| `MCP 환경 흔적` | 환경 흔적이 하나라도 있다. |
| `저장 방식` | 코드 라이브러리가 쓴 파일이다. |
| `스크립트 생성 정황 강함`, `보통`, `약함` | 스크립트 점수가 5 이상, 3–4, 1–2다. |
| `생성형 메시 정황` | [생성형 메시 기준](#생성형-메시-기준) 네 가지를 모두 채운 메시가 있다. |
| `생성형 메시 정황 약함` | 네 가지 중 세 가지만 채운 메시가 있거나, `.3dm`·`.glb` 기준에 맞는 메시가 있다. |
| `판단 보류` | 본 검사를 하지 못했다. 바이트 검색에서 나온 것이 있으면 다른 문장과 함께 나온다. |
| `흔적을 찾지 못함` | 본 검사를 했고, 위의 어느 것도 해당하지 않는다. |

### 결론 쓰는 법

결론을 내리기 전에 확인할 것:

1. **근거가 핵심 객체에 있는가?** 밖에서 가져온 조각상에 스크립트로 만든 조명이 붙어 있다면, 스크립트로 만든 것은 렌더 장면이지 조각상이 아니다.
2. **적혀 있는 "다른 설명"이 이 파일에 해당하는가?** CAD를 쓰는 사람은 늘 정확한 좌표를 입력한다.
3. **더 나은 자료가 있는가?** 원본 `.blend`, 중간 저장본, 작업 기록, 만든 사람과의 대화가 어떤 흔적보다 많은 것을 알려 준다.

| 나온 결과 | 이렇게 쓴다 | 이렇게 쓰지 않는다 |
|---|---|---|
| 스크립트 정황 강함 | 코드로 만든 장면이라는 근거가 강하다. 누가 쓴 코드인지는 이 파일로 알 수 없다. | AI가 만들었다. |
| 환경 흔적만 있음 | 저장할 때 MCP 애드온이 켜져 있었다. | MCP로 만들었다. |
| 메타데이터에 생성기 이름 | 파일에 Tripo의 표식이 남아 있다. | 파일 전체를 Tripo로 만들었다. |
| 생성형 메시 정황 | 생성 서비스의 출력과 형태가 비슷하다. 스캔이나 리메시한 조각도 이런 형태다. | 생성 서비스로 만들었다. |
| 흔적을 찾지 못함 | 이 검사에서는 흔적이 나오지 않았다. | 사람이 만들었다. |
| 판단 보류 | 본 검사를 하지 못해 판단할 수 없다. | 흔적이 없다. |

## 검사 항목

### Blender

| 항목 | 보는 이유 | 다른 설명 |
|---|---|---|
| `blendermcp_*` 장면 속성 | MCP for Blender 애드온이 실행될 때마다 쓴다 | 애드온을 켜 두면 손으로 만든 파일에도 남는다 |
| `polyhaven_*`, `polypizza_*` 속성 | 애드온이 내려받은 에셋에 찍는다 | 에셋 자체는 라이브러리 자료이고 AI 생성물이 아니다 |
| 애드온 임시 폴더의 경로 | 가져오거나 생성한 모델이 애드온을 거쳤다 | – |
| 객체·재질·이미지·경로에 든 생성기 이름 | Tripo, Meshy, Rodin, Hunyuan3D, TRELLIS 등 | 이름은 누구나 붙일 수 있다. Rodin과 trellis는 일반 낱말이기도 하다 |
| 파일에 저장된 Python 스크립트 | 스크립트 속 이름을 장면의 이름과 대조한다 | 이 장면과 상관없는 스크립트일 수 있다 |
| 딱 떨어지는 위치·회전·크기 | 마우스로 옮기면 `1.2385` 같은 값이 남는다 | 숫자 입력, 격자 스냅 |
| (0, 0)에 겹친 노드 | 코드에서 위치를 주지 않으면 `nodes.new()`가 여기에 놓는다 | 손 작업에서는 드물다. 프레임 안의 노드는 세지 않는다 |
| 고치지 않은 기본 도형 | 스크립트는 정육면체·구·원기둥을 조립할 때가 많다 | 사람이 형태를 잡는 초벌 작업도 같다 |
| `Leg_0`, `Leg_1`, `Leg_2` 같은 이름 | 코드의 반복문에서 흔하다. Blender에서 복제하면 `.001`이 붙는다 | 사람이 직접 번호를 매겼다 |
| 기본 도형이 아닌 메시의 딱 떨어지는 꼭짓점 좌표 | `from_pydata`에 숫자 목록을 넘길 때 흔하다 | 격자 스냅으로 그린 메시, CAD에서 가져온 메시 |
| 잘게 쪼개진 UV, 재질 하나, 정사각 텍스처, 고른 모서리 길이를 가진 촘촘한 삼각형 메시 | 생성기 출력에서 흔한 형태다 | 사진 측량, 리메시한 조각, 게임 에셋 |

![왼쪽: 스크립트 장면의 위치와 크기 값은 0.001의 배수에서 반올림 오차 안에 있고, 손 작업을 흉내 낸 장면의 값은 대부분 그렇지 않다. 오른쪽: 스크립트 장면은 재질의 노드 두 개가 모두 (0, 0)에 있고, 다른 장면은 노드 다섯 개가 흩어져 있다](docs/images/round-values.ko.png)

*시험 장면으로 본 두 가지 검사. 왼쪽은 위치와 크기 값이 가장 가까운 0.001 단위에서 떨어진 거리다. Blender는 32비트 숫자로 저장하므로 0.1을 입력해도 정확히 0.1이 아니다. 점선(2 × 10⁻⁶)은 이 오차를 허용하는 기준이다. 오른쪽은 각 장면에서 재질 하나의 노드 위치다. `hand_like.blend`는 불규칙한 값으로 손 작업을 흉내 낸 것이고, 실제로 손으로 만든 파일이 아니다.*

MCP 애드온의 `execute_blender_code`로 보낸 코드는 `.blend`에 **저장되지 않는다**. 파일 안에 스크립트가 있다면 누군가, 또는 무언가가 따로 넣은 것이다.

### Rhino

| 항목 | 보는 이유 |
|---|---|
| 알려진 MCP 서버가 쓰는 사용자 텍스트 키, 문서 문자열, 레이어, 재질 | 일부 서버는 문서에 표식을 남긴다(다음 표) |
| `prompt`, `seed`, `task_id` 같은 키 | 생성 파이프라인이 자주 저장한다. 사람이 붙일 수도 있다 |
| 파일에 적힌 프로그램 이름 | Rhino 같은 프로그램이 썼는지, `rhino3dm` 같은 라이브러리가 썼는지 알 수 있다 |
| 문서 메모에 적힌 Claude, ChatGPT, MCP 같은 말 | 누군가 적어 둔 설명일 수 있으므로 문맥을 읽는다 |
| 객체 이름, 번호 이름, 한 번만 저장된 파일, 딱 떨어지는 좌표 | 코드로 만들었다는 약한 정황 |
| 텍스처가 있는 촘촘하고 고른 삼각형 메시 | NURBS 모델러에 있다면 밖에서 가져온 것이다. 스캔도 형태가 같다 |

2026년 12월에 Rhino MCP 서버 8종의 소스를 읽었다. **그중 5종은 표식을 남기지 않는다.** 그래서 Rhino 파일에서는 아무것도 안 나오는 일이 흔하고, 안 나왔다는 사실에 큰 의미는 없다.

| MCP 서버 | 파일에 남기는 것 |
|---|---|
| SerjoschDuering/rhino-mcp, reer-ide/rhino_mcp | `short_id`, `created_at`, `bbox` 같은 객체 사용자 텍스트. 뷰포트를 캡처하면 사람이 그린 객체에도 `short_id`를 붙이고 `MCP_Annotations` 레이어를 남긴다. |
| tanishqbhattad/rhino-mcp | `ai:`로 시작하는 문서 문자열, 객체 표식 `ai_provenance`와 `ai_session`, `AI_<레이어>` 이름의 재질 |
| jingcheng-chen/rhinomcp, 4kk11/RhinoMCPServer, mcneel/RhinoAI, always-tinkering/rhinoMcpServer, fernandomaytorena/RhinoMCP | 자동으로 남기는 표식 없음 |

소스를 읽어 확인한 내용이다. Rhino에서 이 서버들로 직접 만든 파일로는 확인하지 않았다.

### GLB와 glTF

| 출처 | `asset.generator` | 자주 나오는 이름 |
|---|---|---|
| Tripo | `https://tripo3d.ai` | `tripo_node_<uuid>`, `tripo_mesh_<uuid>` |
| Meshy | `libmeshy`, `meshy-scene`, `pygltflib@…` | 파일 이름 `Meshy_AI_…`, 이미지 `base_color`, `metallic_roughness` |
| Hyper3D Rodin | `Khronos glTF Blender I/O …` | 노드·메시·재질이 모두 `model`, 이미지 `texture_metallic-texture_roughness` |
| TRELLIS, Hunyuan3D-2(공개 코드) | `https://github.com/mikedh/trimesh` | `world`, `geometry_0` |

공개 샘플과 소스에서 확인했다. 샘플은 Tripo 5개, Meshy 15개, Rodin 7개, 나머지는 2개씩이다. `trimesh`와 `pygltflib`는 일반 변환 스크립트도 쓰므로, 이것만으로는 "라이브러리가 쓴 파일"로만 센다.

GLB에서 읽는 것은 JSON 부분뿐이다. 삼각형·재질·이미지의 개수와 이름은 알지만, 꼭짓점 좌표나 텍스처 그림은 보지 않는다.

### 생성형 메시 기준

면이 5,000개 이상인 메시만 본다. 기준값은 모두 어림값이다.

| 형식 | 조건 | 세기 |
|---|---|---|
| `.blend` | ① 삼각형이 99% 이상<br>② 점 하나당 UV 점이 1.6개 이상(UV가 잘게 쪼개짐)<br>③ UV가 있고 재질이 하나 이하이며, 파일에 한 변이 1,024 px 이상인 정사각 이미지가 있음<br>④ 모서리 길이의 변동계수가 0.5 미만(길이가 고름) | 넷 다 맞으면 보통, 셋이면 약함 |
| `.3dm` | 삼각형 99% 이상, 텍스처 좌표 있음, 모서리 변동계수 0.5 미만 | 셋 다 맞으면 약함 |
| `.glb`, `.gltf` | 메시 2개 이하, 재질 2개 이하, 이미지 1개 이상 | 다 맞으면 약함. 생성기 이름이 이미 나왔으면 따로 세지 않는다. |

`.blend`에서는 그 메시를 쓰는 객체에 모디파이어나 버텍스 그룹이 있거나, 메시에 셰이프 키가 있으면 세지 않는다.

### 알아보는 생성기 이름

이름, 경로, 메타데이터에서 아래 이름을 찾는다. 대소문자는 가리지 않는다.

| 종류 | 이름 |
|---|---|
| 생성 서비스와 모델 | Tripo(TripoSR, TripoSG 포함), Meshy, Hyper3D Rodin, Hunyuan3D, TRELLIS, Luma Genie, Kaedim, Sloyd, CSM(`csm.ai`), 3DAIStudio, SudoAI |
| 연구용 모델 | Shap-E, Point-E, DreamFusion, DreamGaussian, InstantMesh, Stable Fast 3D(SF3D) |
| 일반 표시 | `text-to-3d`, `image-to-3d`, `ai-generated`, `generated by ai` |

Rodin(Hyper3D 포함)이나 TRELLIS만 일치하면 항상 약함으로 센다. 조각가 로댕이나 격자 울타리(trellis)일 수 있어서다.

### 항목 ID 전체 목록

보고서의 항목 끝에 붙는 ID와, 그 항목이 나오는 조건이다. 형식을 누르면 펼쳐진다. 세기의 숫자는 약함 1, 보통 2, 강함 3이다.

<details>
<summary><b>Blender</b> (<code>blend.*</code>)</summary>

| ID | 묶음 | 세기 | 조건 |
|---|---|---|---|
| `blend.mcp_asset` | 직접 | 3 | `polyhaven_*`나 `polypizza_*` 속성이 있다 |
| `blend.mcp_temp_path` | 직접 | 3 | 이미지·라이브러리·텍스트 경로에 `blendermcp_model_`이나 `hunyuan_glb_`가 있다 |
| `blend.generator_name` | 직접 | 1–2 | 이름·경로·속성 값에 생성기 이름이 있다. 일반 낱말이기도 한 이름뿐이면 1 |
| `blend.generator_name_set` | 직접 | 1–2 | 한 서비스가 쓰는 이름의 조합이 모두 있다(파일 이름도 본다). Rodin의 객체·이미지 이름은 2, 나머지는 1 |
| `blend.generation_keys` | 직접 | 2 | 속성 이름이 `prompt`, `negative_prompt`, `seed`, `task_id`, `job_id`, `request_id`, `generation_id`, `model_version`, `generated_by`, `generator`, `ai_model`, `llm`이거나 `mcp`로 시작한다 |
| `blend.mcp_env` | 환경 | 3 | `blendermcp_*` 속성이 있다 |
| `blend.embedded_script` | 스크립트 | 2–3 | 저장된 Python 스크립트에 객체를 만드는 코드가 있다. 스크립트 속 문자열이 장면의 이름과 일치하면 3 |
| `blend.round_transforms` | 스크립트 | 1–3 | 기본값이 아닌 위치·회전·크기 값이 6개 이상이고 90% 이상이 딱 떨어지면 2, 값이 20개 이상이면 3. 70–90%면 1 |
| `blend.node_overlap` | 스크립트 | 2–3 | 프레임 밖 노드가 (0, 0)에 2개 이상 겹친 노드 트리가 있다. 그런 트리가 둘 이상이거나 한 트리에 3개 이상 겹치면 3 |
| `blend.typed_vertices` | 스크립트 | 2–3 | 기본 도형이 아니고 점이 8개 이상인 메시에서 좌표의 95% 이상이 딱 떨어진다. 그런 메시가 3개 이상이면 3 |
| `blend.stock_primitives` | 스크립트 | 1–2 | 메시 3개 이상 중 70% 이상이 기본 도형 그대로다. 6개 이상 중 80% 이상이면 2 |
| `blend.indexed_names` | 스크립트 | 1–2 | `Leg_0`, `Leg_1`, `Leg_2`처럼 이어지는 이름이 3개 이상이다. 6개 이상 이어지거나 묶음이 둘 이상이면 2 |
| `blend.generated_mesh_shape` | 메시 | 1–2 | [생성형 메시 기준](#생성형-메시-기준) 참고 |
| `blend.script_style` | 문체 | 1 | 객체를 만드는 스크립트에 장면을 비우고 시작하기, 단계 주석 3개 이상, 주석 비율 15% 이상, docstring 2개 이상, 완료 메시지 출력, 이모지 중 둘 이상이 있다 |
| `blend.node_round_layout` | 문체 | 1 | 노드가 4개 이상이고 좌표가 모두 10의 배수인 재질·월드 노드 트리가 있다 |
| `blend.all_named` | 문체 | 1 | 객체가 5개 이상이고 기본 이름이 하나도 없다 |
| `blend.dragged_transforms` | 참고 | 1 | 값이 6개 이상이고 딱 떨어지는 값이 30% 이하다 |
| `blend.hand_work` | 참고 | 1 | 아마추어, 웨이트, 셰이프 키, 멀티레졸루션, 그리스 펜슬, 액션, 좌표가 불규칙한 메시가 있다 |
| `blend.cad_tessellation` | 참고 | 1 | UV가 없고 가늘고 긴 삼각형이 많은 메시다. CAD에서 내보낸 형태다 |
| `blend.text_block` | 참고 | 1 | 객체를 만들지 않는 텍스트 블록이 있다 |
| `blend.secret_in_file` | 주의 | 3 | 이름이 키나 비밀번호 같은 속성에 값이 있다 |
| `blend.secret_in_text` | 주의 | 3 | 스크립트나 글 속에서 키로 보이는 값을 가렸다 |

"딱 떨어진다"는 위치·크기·꼭짓점 좌표는 소수 셋째 자리, 회전은 도 단위로 소수 둘째 자리까지라는 뜻이다. 처음 열었을 때 있는 카메라와 조명이 제자리에 있으면 세지 않는다. 기본 도형은 정육면체, 평면, 원, UV 구, 아이코스피어, 원기둥, 원뿔, 토러스, 그리드, 원숭이 머리를 알아본다.

</details>

<details>
<summary><b>Rhino</b> (<code>3dm.*</code>)</summary>

| ID | 묶음 | 세기 | 조건 |
|---|---|---|---|
| `3dm.mcp_user_text` | 직접 | 3 | `ai:`로 시작하는 키가 있거나, `created_at`·`bbox` 키가 `short_id`와 함께 있다 |
| `3dm.mcp_material` | 직접 | 2 | 재질 이름이 `AI_`로 시작한다 |
| `3dm.generation_keys` | 직접 | 2 | `blend.generation_keys`와 같은 키 이름이 있거나, `short_id` 없이 `created_at`·`bbox`만 있다 |
| `3dm.notes_mention` | 직접 | 2 | 문서 메모에 Claude, ChatGPT, `GPT-4`, OpenAI, Gemini, Copilot, Codex, LLM, MCP, `AI-generated`, `generated by`, `generated with`가 있다 |
| `3dm.generator_name` | 직접 | 1–2 | 이름·메모·사용자 텍스트에 생성기 이름이 있다 |
| `3dm.generator_name_set` | 직접 | 1–2 | 한 서비스가 쓰는 이름의 조합이 모두 있다 |
| `3dm.mcp_env` | 환경 | 3 | `short_id` 키나 `MCP_Annotations` 레이어가 있다 |
| `3dm.written_by_library` | 저장 | 2 | 프로그램 이름이 비어 있고 openNURBS가 쓴 파일이다 |
| `3dm.indexed_names` | 스크립트 | 1–2 | `blend.indexed_names`와 같다 |
| `3dm.all_named` | 스크립트 | 1 | 객체가 5개 이상이고 80% 이상에 이름이 있다 |
| `3dm.single_save` | 스크립트 | 1 | 프로그램이 저장한 파일에 객체가 8개 이상인데 한 번만 저장됐다(만든 시각과 마지막 수정 시각이 같다) |
| `3dm.generated_mesh_shape` | 메시 | 1 | [생성형 메시 기준](#생성형-메시-기준) 참고 |
| `3dm.round_coordinates` | 문체 | 1 | 경계 좌표가 12개 이상이고 95% 이상이 딱 떨어진다 |
| `3dm.saved_by_app` | 참고 | 1 | 저장한 프로그램의 이름 |
| `3dm.user_text_present` | 참고 | 1 | 알려지지 않은 사용자 텍스트 키가 있다 |
| `3dm.unnamed` | 참고 | 1 | 객체가 5개 이상이고 이름이 있는 것은 10% 이하다 |
| `3dm.hand_work` | 참고 | 1 | 치수·주석·해치, 저장한 뷰, 그룹, 블록, 템플릿 기본 레이어가 있다 |
| `3dm.secret_in_file` | 주의 | 3 | 키나 비밀번호 같은 이름의 사용자 텍스트에 값이 있다 |
| `3dm.secret_in_text` | 주의 | 3 | 글 속에서 키로 보이는 값을 가렸다 |

</details>

<details>
<summary><b>GLB와 glTF</b> (<code>glb.*</code>)</summary>

| ID | 묶음 | 세기 | 조건 |
|---|---|---|---|
| `glb.generator_name` | 직접 | 1–3 | 생성기 이름이 `asset.generator`에 있으면 3, 다른 이름이나 `extras`에만 있으면 2, 일반 낱말이기도 한 이름뿐이면 1 |
| `glb.generator_name_set` | 직접 | 1–2 | `blend.generator_name_set`과 같다 |
| `glb.written_by_library` | 저장 | 2 | `asset.generator`에 `trimesh`나 `pygltflib`가 있다 |
| `glb.generated_mesh_shape` | 메시 | 1 | [생성형 메시 기준](#생성형-메시-기준) 참고 |
| `glb.writer` | 참고 | 1 | 항상 나온다. `asset.generator`의 값과 메시·삼각형·재질·이미지 개수 |
| `glb.secret_in_text` | 주의 | 3 | 글 속에서 키로 보이는 값을 가렸다 |

</details>

<details>
<summary><b>모든 파일</b> (<code>raw.*</code>, <code>session.*</code>)</summary>

| ID | 묶음 | 세기 | 조건 |
|---|---|---|---|
| `raw.tripo3d.ai`, `raw.blendermcp_model`, `raw.hunyuan_glb`, `raw.ai_provenance`, `raw.ai_session` | 직접 | 2 | 그 문자열이 파일의 바이트에 있다 |
| `raw.polyhaven_id`, `raw.polypizza_id` | 직접 | 2 | 위와 같다. 본 검사를 하지 못했을 때만 나온다 |
| `raw.blendermcp`, `raw.MCP_Annotations` | 환경 | 2 | 위와 같다. 본 검사를 하지 못했을 때만 나온다 |
| `raw.import_bpy` | 스크립트 | 2 | 위와 같다. 본 검사를 하지 못했을 때만 나온다 |
| `raw.generator_name` | 직접 | 1 | 바이트에 생성기 이름이 있다. 본 검사를 하지 못했을 때만 나온다 |
| `session.code_with_names` | 세션 | 1–3 | [내 LLM 세션 기록과 대조](#내-llm-세션-기록과-대조) 참고 |

</details>

## 내 LLM 세션 기록과 대조

내 컴퓨터에서 만든 파일이면 `--sessions`가 가장 쓸모 있다. 파일을 단순히 코드가 아니라 LLM과 잇는 거의 유일한 방법이다.

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py model.blend --sessions
```

Claude Code(`~/.claude/projects`)와 Codex(`~/.codex/sessions`, `~/.codex/archived_sessions`)의 기록을 `.jsonl`과 `.jsonl.zst` 모두 찾는다. 아래 조건을 모두 만족할 때만 일치로 센다.

- 파일 속의 구별되는 이름이 두 개 이상 나온다. 5자가 안 되는 이름과 `Cube`, `Light` 같은 흔한 이름은 뺀다.
- 이름이 **도구 호출**, 즉 에이전트가 쓴 코드 안에 있다. 대화 글과 도구의 출력은 세지 않으므로, 파일을 들여다보기만 한 세션은 걸리지 않는다.
- 같은 호출 안에 Blender, Rhino, CAD 코드가 있다.
- 기록에 시각이 있고, 그 시각이 파일의 수정 시각보다 앞선다.

| 저장 전 마지막 일치 | 세기 |
|---|---|
| 24시간 안, 이름 3개 이상 | 강함 |
| 24시간 안, 이름 2개 | 보통 |
| 24시간보다 전 | 약함. 이름을 물려받은 이전 버전일 때가 많다. |

보고서에 기록의 경로와 줄 번호가 나온다. "이 세션이 만들었다"고 말하기 전에 그 줄을 열어, 이 파일을 저장한 명령이 있는지 확인한다.

저장 시각은 파일의 수정 시각으로 본다. 복사하거나 내려받으면서 시각이 바뀌었다면 원본으로 검사한다. 남에게 받은 파일이면 일치하는 기록이 없는 것이 당연하다.

알아 둘 것:

- **본 검사를 하지 못하면 세션도 대조하지 않는다.** 대조할 이름을 본 검사에서 얻기 때문이다. 이때는 보고서 위쪽의 `주의:` 줄에 세션 기록을 대조하지 않았다고 나온다.
- **기록이 다른 곳에 있으면** 폴더를 직접 준다. 예: `--sessions ~/backup/claude-logs`. 이때 기본 위치는 보지 않는다.
- **`--facts`만 주면** facts 파일의 수정 시각을 저장 시각으로 본다. 원본 파일이 있으면 함께 준다: `detect.py model.blend --facts model.blend.facts.json --sessions`
- **보고서에는 세션이 3개까지** 나온다. JSON의 `sessions`에는 10개까지 들어간다.
- **만든 세션이 1순위가 아닐 수도 있다.** 이전 스크립트를 복사해 조금만 고친 세션이라면 이름 대부분이 그 기록에 다시 나타나지 않는다.

## 안전과 개인 정보

- **파일은 읽기만 한다.** 검사하는 파일은 바꾸지 않는다. `--out`으로 지정한 폴더에만 결과를 쓴다.
- **`.blend` 안의 스크립트는 실행하지 않는다.** Blender를 초기 설정으로, 스크립트 자동 실행을 끈 채로 연다.
- **검사기는 네트워크로 아무것도 보내지 않는다.** 단, `uv`는 Python 패키지 두 개를 내려받는다. 에이전트로 쓰면 에이전트가 보고서를 보게 되고, 그 에이전트의 데이터 정책이 적용된다.
- **세션 기록은 개인 대화다.** `--sessions`를 줄 때만 읽는다. 보고서에는 기록 경로(사용자 이름이 들어 있다), 줄 번호, 시각, 도구 이름, 일치한 이름이 나오고 대화 내용은 나오지 않는다.
- **`--out` 파일은 남에게 주기 전에 확인한다.** facts 파일에는 검사한 파일의 경로(사용자 이름이 들어갈 수 있다), 객체·재질·이미지의 이름과 경로, 사용자 속성과 문서 메모, 장면에 저장된 스크립트의 전문(하나에 20만 자까지)이 들어 있다. `--sessions`를 썼다면 trace 파일에 기록 경로도 들어간다. 키처럼 보이는 값은 아래 설명처럼 먼저 가린다.

### `.blend` 파일 속 API 키

MCP for Blender 애드온에 API 키를 넣으면 `.blend`에 평문으로 저장될 수 있다. 그 파일을 받은 사람은 키도 받는 셈이다. 이름이 키나 비밀번호처럼 보이는 속성이나 사용자 텍스트에 값이 있으면 검사기가 경고한다. 길이나 위치만 보여 주고 값은 보여 주지 않는다.

저장된 스크립트, 메모, 이름 같은 글 속의 키와 비밀번호도 가린다. 보고서와 `--out`, `--json` 결과에 모두 적용된다. `<가림: 45자>`처럼 길이만 남기고, 어디에 있었는지는 보고서에 적는다. 가리는 값은 세 가지다.

- `sk-`, `ghp_`, `tsk_`, `msy_`, `AKIA`로 시작하는 키나 개인 키 블록처럼 알려진 형식
- `API_KEY = "…"`, `--api-key …`, `Bearer …`, `?token=…`처럼 키를 뜻하는 이름에 붙은 값
- 따옴표 안의 긴 무작위 문자열

**형태로 찾기 때문에 놓치는 키가 있을 수 있다.** 평범한 이름에 넣은 짧은 키나 여러 조각을 이어 붙인 키는 알아보지 못한다. 키가 아닌 문자열을 가릴 수도 있다. 결과를 남에게 주기 전에 확인한다.

결과에서만 가리고 원본 파일의 키는 그대로 둔다. 이미 남에게 준 파일에 키가 있었다면 그 키를 폐기하고 새로 발급받는다.

## 한계

- **흔적은 쉽게 지워진다.** 이름을 바꾸거나, 변환을 적용하거나, 메시를 합치거나, 다른 프로그램에서 다시 내보내면 대부분 사라진다.
- **이 결과만으로 누군가를 의심하지 않는다.** 과제나 외주물이라면 만든 사람에게 물어볼 이유 정도로만 쓴다. 스크립트를 쓰는 사람도 같은 흔적을 남긴다.
- **좌표가 지저분하다고 손 작업인 것은 아니다.** 난수나 삼각함수를 쓰는 스크립트도 그런 좌표를 만든다.
- **좌표만 흔든 복제본은 찾지 못한다.** 연결 구조가 같고 꼭짓점만 무작위로 옮긴 메시는 스크립트 결과로 잡아내지 못한다.
- **STL, OBJ, FBX, STEP은 지원하지 않는다.** 바이트만 검색하고 판단은 보류한다. 특히 STL에는 출처를 알 만한 정보가 거의 남지 않는다.
- **아주 큰 파일은 일부만 본다.** `.blend`에서 면이 200만 개를 넘는 메시는 삼각형 비율, UV, 모서리 길이를 재지 않으므로 생성형 메시로 잡히지 않는다. 이런 메시가 있으면 보고서 위쪽의 `주의:` 줄에 이름과 면 개수가 나온다. `.3dm`은 객체 2만 개까지만 자세히 읽고, 큰 메시는 면을 많아야 4만 개까지 골라서 잰다. GLB는 이름을 5,000개까지만 본다.
- **렌더 이미지는 대상이 아니다.** 3D 파일을 검사하는 도구이고, 그 그림은 보지 않는다.
- **도구는 바뀐다.** 표식은 2026년 12월 21~22일에 확인했다. 도구가 업데이트되면 맞지 않을 수 있다.

표식마다 어떻게 확인했는지는 [`references/traces.md`](references/traces.md)에 적었다.

## 작동 방식

```text
.blend     -> 뒤에서 실행한 Blender -> blend_probe.py  -> 사실 ─┐
.3dm       -> rhino3dm              -> rhino_probe.py  -> 사실 ─┼-> rules.py -> 항목 -> 판정
.glb/.gltf -> 파일의 JSON 부분      -> detect.py       -> 사실 ─┤
모든 파일  -> 바이트 검색           -> detect.py       ────────┘
--sessions -> 이 컴퓨터의 LLM 기록  -> session_link.py -> 항목 -> 판정
```

프로브는 사실만 모으고 판단하지 않는다. 키와 비밀번호는 `redact.py`가 판정이나 저장 전에 가린다. 규칙은 사실을 항목으로 바꾸는 순수 Python 코드라서 Blender나 Rhino 없이도 시험할 수 있다.

| 경로 | 내용 |
|---|---|
| `SKILL.md` | 에이전트가 따르는 절차 |
| `scripts/detect.py` | 명령줄 진입점, 바이트 검색, glTF 읽기, 보고서 |
| `scripts/blend_probe.py` | Blender 안에서 사실을 읽는다 |
| `scripts/rhino_probe.py` | `.3dm` 파일에서 사실을 읽는다 |
| `scripts/rules.py` | 검사 규칙과 판정 |
| `scripts/markers.json` | 알려진 도구의 표식 |
| `scripts/redact.py` | 결과에서 키와 비밀번호를 가린다 |
| `scripts/session_link.py` | 세션 기록 대조 |
| `references/traces.md` | 표식별 근거와 알려진 한계 |
| `tests/` | 자동 시험과 시험 파일을 만드는 스크립트 |
| `docs/images/` | 두 README에 쓰는 그림 |
| `docs/make_figures.py`, `docs/render_fixtures.py` | 시험 파일로 그 그림을 다시 그린다(`report-glb.png`는 제외) |

## 새 도구 추가

새 도구는 대부분 코드를 고치지 않고 `scripts/markers.json`에 항목만 추가하면 된다.

| 구역 | 용도 |
|---|---|
| `generator_terms` | 이름·경로·메타데이터에서 찾을 서비스 이름 |
| `name_sets` | 서비스가 항상 함께 내보내는 고정된 이름의 조합 |
| `property_prefixes` | 애드온이 쓰는 Blender 속성 |
| `path_terms` | 애드온이 쓰는 임시 폴더 이름 |
| `suspicious_prop_keys` | `prompt`, `seed`처럼 여러 도구가 함께 쓰는 속성 이름 |
| `rhino_user_string_keys`, `rhino_doc_string_prefixes`, `rhino_layer_names`, `rhino_material_names` | Rhino MCP 서버가 남기는 표식 |
| `gltf_library_writers` | GLB를 쓰는 라이브러리 |
| `raw_byte_markers` | 본 검사를 못 하거나 본 검사로 읽을 수 없을 때 찾을 문자열 |

소스 파일이나 샘플 개수처럼 표식을 어떻게 확인했는지 `verified`에 적는다. 일반 낱말이기도 한 생성기 이름에는 `ambiguous`를 `true`로 둔다. 그다음 자동 시험을 돌린다.

예를 들어 새 생성 서비스의 이름은 `generator_terms`에 이렇게 추가한다. `NewTool`은 지어낸 이름이다. 앞뒤의 `(?<![a-z])`와 `(?![a-z])`는 다른 낱말의 일부가 걸리지 않게 한다.

```json
{
  "regex": "(?i)(?<![a-z])newtool(?![a-z])",
  "tool": "NewTool",
  "ambiguous": false,
  "verified": "공개 GLB 샘플 3개의 asset.generator (2027-01)"
}
```

출처를 아는 파일이 가장 큰 도움이 된다. 특히 손으로 만든 피규어, 생성 서비스에서 받아 고치지 않은 파일, Rhino가 저장한 `.3dm`이 필요하다. 줄 수 있는 파일이 있으면 이슈를 열어 달라. API 키와 개인 정보는 먼저 지운다.

## 시험

```bash
uv run --with rhino3dm --with zstandard python -m unittest discover -s tests
```

시험에 쓰는 `.blend`와 `.3dm` 파일은 시험이 직접 만든다. Blender나 `rhino3dm`이 없으면 그것이 필요한 시험은 건너뛴다. 통과했다는 결과를 믿기 전에 건너뛴 개수를 확인한다.

그림을 다시 그리려면 스크립트에 빈 작업 폴더를 준다. Blender, `matplotlib`, Pillow가 필요하다.

```bash
python docs/make_figures.py /tmp/trace-figures
```

시험 장면을 새로 만들고, 그림의 숫자는 `detect.py`와 렌더 단계가 쓴 JSON에서 읽는다.

## 문제 해결

| 나오는 말 | 원인과 해결 |
|---|---|
| `판단 보류` | 본 검사를 하지 못했다. `--no-blender`로 직접 끈 경우가 아니면, 보고서 위쪽의 `주의:` 줄에 이유가 나온다. |
| `Blender를 찾지 못해 …` | Blender를 찾지 못했다. `--blender 경로`를 주거나 환경 변수 `BLENDER`를 정한다. |
| `Blender 프로브 실패: …` | Blender는 실행됐지만 검사가 실패했다. 아주 큰 파일이면 `--timeout`을 늘려 본다. |
| `rhino3dm이 없어 …` | `uv run --with rhino3dm …`으로 실행하거나 패키지를 설치한다. |
| `압축을 풀지 못해 …`, 또는 세션 기록을 읽지 못했다는 말 | zstd를 풀 방법이 없다. `--with zstandard`를 붙이거나 Python 3.14 이상을 쓴다. |
| `지원하지 않는 확장자다` | 지원하지 않는 파일 종류라 바이트만 검색했다. |
| 종료 코드 `2` | 파일이 없거나 읽지 못했다. `파일이 없다: …`나 `읽지 못했다: …`에 파일 이름이 나온다. 손상된 GLB가 여기에 해당한다. |
| 종료 코드는 `0`인데 `판단 보류` | 정상 동작이다. 손상된 `.blend`처럼 Blender가 열지 못한 파일도 보고서는 나오기 때문이다. `주의:` 줄이나 JSON의 `notes`를 본다. |
| `--sessions`를 줬는데 세션 항목이 없다 | `주의:` 줄에 `세션 기록을 대조하지 않았다`가 있으면 본 검사를 하지 못한 것이다. 없으면 일치하는 기록이 없는 것이다. |
| `메시 …개는 면이 너무 많아 …` | 면이 200만 개를 넘는 메시다. 생성형 메시인지는 판단하지 않았다. |
| `파일에 구별되는 이름이 없어 …` | 객체 이름이 `Cube`처럼 기본 이름이거나 짧아서 세션과 대조할 수 없다. |
| `--blender`로 준 것과 다른 Blender가 실행된다 | 그 경로에 파일이 없으면 다음 후보를 쓴다. 경로를 확인한다. macOS에서는 `Blender.app`이 아니라 그 안의 `Contents/MacOS/Blender`를 준다. |
| `--out` 폴더에 결과가 빠져 있다 | 이름이 같은 파일이 서로 덮어썼다. 폴더를 나눈다. |

결과가 틀린 것 같으면 `blend.round_transforms` 같은 항목 ID와 파일을 실제로 만든 방법을 적어 [이슈를 열어 달라](https://github.com/jongsu-king/llm-3d-trace/issues). 무엇이든 첨부하기 전에 API 키와 개인 정보를 지운다.

## 인용

이 소프트웨어를 썼다면 이렇게 인용한다.

> Lim, J. (2026). *llm-3d-trace: looking for LLM, MCP, script and AI-generator traces in 3D files* (v0.1.0). Zenodo. https://doi.org/10.5281/zenodo.25510663

- 모든 버전(항상 최신 버전으로 연결): [10.5281/zenodo.25510662](https://doi.org/10.5281/zenodo.25510662)
- 버전 0.1.0: [10.5281/zenodo.25510663](https://doi.org/10.5281/zenodo.25510663)
- 기계가 읽는 인용 정보: [`CITATION.cff`](CITATION.cff)

## 라이선스

[MIT](LICENSE)
