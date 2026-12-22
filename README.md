# llm-3d-trace

[English](README.en.md)

Blender(`.blend`), Rhino(`.3dm`), GLB/glTF 파일에 LLM, MCP, 스크립트, AI 3D 생성기가 쓰인 흔적이 있는지 검사하는 에이전트 스킬이다. 에이전트가 `SKILL.md`를 읽고 `scripts/detect.py`를 실행한다.

파일만으로 "LLM이 만들었다"를 증명할 수는 없다. LLM이 쓴 스크립트와 사람이 쓴 스크립트는 파일에 같은 흔적을 남긴다. 그래서 확률을 내지 않고 근거를 종류별로 나눠 보고한다.

| 근거 | 예 |
|---|---|
| 세션 기록 | 이 컴퓨터의 Claude Code·Codex 기록에 저장 직전 같은 이름을 쓴 코드가 있음(`--sessions`를 줄 때만 읽음) |
| 직접 흔적 | Tripo·Meshy·Rodin의 이름, Rhino MCP 서버가 붙인 사용자 텍스트 |
| 환경 흔적 | 저장할 때 MCP for Blender 애드온이 켜져 있었음. 손으로 만든 파일에도 남음 |
| 저장 방식 | 3D 프로그램이 아니라 trimesh 같은 라이브러리가 파일을 씀 |
| 스크립트 정황 | 원점에 겹친 노드, 딱 떨어지는 좌표, `Leg_0, Leg_1` 같은 이름 |
| 생성형 메시 정황 | 촘촘한 삼각형, 잘게 쪼개진 UV |

## 상태

| 항목 | 상태 |
|---|---|
| 자동 시험 | 57개 통과(Python 3.12, 3.14, Blender 5.2.2, macOS) |
| Blender에 들어 있는 `.blend` 20개 | 19개는 스크립트 정황 없음, 1개 약함. 대부분 브러시·노드 파일이라 피규어 대조군은 아님 |
| 스크립트로 만든 실제 `.blend` | 모두 "강함". 한 작업에서 나온 파일들이라 독립된 표본이 아님 |
| Rhino | rhino3dm으로 만든 시험 파일만 확인. Rhino가 저장한 파일은 시험하지 않음 |
| 손으로 만든 피규어, 생성 서비스의 실제 메시 | 시험하지 않음 |

**오탐률과 검출률은 모른다.** 소스를 확인한 Rhino MCP 서버 8종 중 5종은 파일에 표식을 남기지 않는다. STL, OBJ, FBX, STEP은 지원하지 않는다. 자세한 근거와 한계는 [`references/traces.md`](references/traces.md)에 있다.

## 설치

Claude Code에서는 스킬 폴더에 내려받는다.

```bash
git clone https://github.com/jongsu-king/llm-3d-trace ~/.claude/skills/llm-3d-trace
```

- [uv](https://docs.astral.sh/uv/)가 있으면 필요한 패키지(`rhino3dm`, `zstandard`)는 실행할 때 받는다.
- `.blend` 본 검사에는 설치된 Blender가 필요하다. Rhino는 없어도 된다.

## 사용

에이전트에게 이렇게 말하면 된다.

- "이 피규어 AI로 만든 거야?"
- "이 blend 파일 블렌더 MCP로 만든 건지 확인해줘"
- "외주로 받은 라이노 파일 출처 좀 봐줘"

스크립트를 직접 실행할 수도 있다. 보고서는 한국어로 나온다.

```bash
uv run --with rhino3dm --with zstandard python scripts/detect.py model.blend part.3dm figure.glb
```

| 옵션 | 뜻 |
|---|---|
| `--out 폴더` | 읽은 사실과 판정을 JSON으로 저장 |
| `--json` | 보고서 대신 JSON 출력 |
| `--sessions [폴더 ...]` | 이 컴퓨터의 LLM 세션 기록과 대조 |
| `--blender 경로` | Blender 실행 파일 지정 |
| `--no-blender` | Blender 없이 바이트 검색만 |

## 주의

- 흔적이 없다는 것은 사람이 만들었다는 뜻이 아니다. 흔적은 쉽게 지워지고, 다른 프로그램에서 다시 내보내면 대부분 사라진다.
- 과제나 외주물의 부정행위를 이 결과만으로 단정하지 않는다.
- 검사하는 파일은 읽기만 한다. `.blend` 안에 든 스크립트는 실행하지 않는다.
- `--sessions`는 개인 대화 기록을 읽는다. 검사기는 네트워크로 아무것도 보내지 않는다.
- MCP for Blender 애드온에 넣은 API 키는 `.blend`에 평문으로 남을 수 있다. 검사기는 키가 있다는 것만 알리고 값은 출력하지 않는다.
- 파일 안의 스크립트·메모·이름에 적힌 키와 비밀번호는 보고서와 JSON에서 `<가림: 45자>`처럼 가린다. 형태로 찾기 때문에 놓칠 수 있으니 남에게 주기 전에 확인한다. 원본 파일의 키는 그대로 있다.

## 폴더

| 경로 | 내용 |
|---|---|
| `SKILL.md` | 에이전트가 따르는 절차 |
| `scripts/detect.py` | 검사기 |
| `scripts/blend_probe.py`, `scripts/rhino_probe.py` | 파일에서 사실을 읽는 부분 |
| `scripts/rules.py`, `scripts/markers.json` | 판정 규칙, 도구별 표식 목록 |
| `scripts/redact.py` | 보고서와 JSON에서 키·비밀번호 가리기 |
| `scripts/session_link.py` | 세션 기록 대조 |
| `references/traces.md` | 항목별 근거와 한계 |
| `tests/` | 자동 시험 |

```bash
uv run --with rhino3dm --with zstandard python -m unittest discover -s tests
```

## 라이선스

MIT
