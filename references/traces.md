# 흔적의 근거와 한계

2026-12-21~22에 확인한 내용이다. 도구가 바뀌면 달라진다.

## Blender

| 항목 | 왜 생기나 | 확인 |
|---|---|---|
| `blendermcp_*` 장면 속성 | MCP for Blender 애드온이 실행될 때 `blendermcp_server_running`을 장면에 쓴다. 애드온이 없는 Blender 5에서 열면 `bl_system_properties_get()`에 남아 있다 | 애드온 v1.8 소스, Blender 5.2.2 저장 실험 |
| `blendermcp_*_api_key` | 키를 장면 속성으로 저장하면 `.blend`에 평문으로 남는다 | 같은 저장 실험 |
| `polyhaven_*`, `polypizza_*` | 애드온이 내려받은 에셋에 찍는다. 에셋 자체는 생성물이 아니다 | 애드온 v1.8 소스 |
| 원점에 쌓인 노드 | `nodes.new()`는 위치를 주지 않으면 (0, 0)에 놓는다 | Blender 5.2.2 실험 |
| 딱 떨어지는 변환값 | 코드에 적은 숫자. 숫자 입력이나 스냅도 같다 | 일반 지식 |
| 기본 도형 그대로 | 점·선·면 개수로 판별한다 | Blender 5.2.2에서 센 값 |
| `Leg_0, Leg_1` 이름 | 반복문의 f-string. Blender 복제는 `.001`을 붙인다 | 일반 지식 |

`execute_blender_code`가 실행한 코드 자체는 `.blend`에 저장되지 않는다. 텍스트 블록이 있다면 누군가 따로 넣은 것이다.

노드 겹침은 처음에 "같은 좌표에 둘 이상"으로 잡았다가, Blender에 들어 있는 사람이 만든 파일 넷에서 오탐이 나와 "프레임 밖에서 원점에 둘 이상"으로 좁혔다.

## Rhino

| MCP 서버 | 파일에 남기는 것 |
|---|---|
| SerjoschDuering/rhino-mcp, reer-ide/rhino_mcp | 객체 사용자 텍스트 `short_id`, `created_at`, `layer`, `type`, `bbox`, `name`, `description`. 뷰포트를 캡처하면 사람이 그린 객체에도 `short_id`를 붙이고 `MCP_Annotations` 레이어를 남긴다 |
| tanishqbhattad/rhino-mcp | 문서 문자열 `ai:brief`, `ai:sessions` 등, 객체 `UserDictionary`의 `ai_provenance`, `ai_session`, 재질 `AI_<레이어>` |
| jingcheng-chen/rhinomcp, 4kk11/RhinoMCPServer, mcneel/RhinoAI, always-tinkering/rhinoMcpServer, fernandomaytorena/RhinoMCP | 자동으로 남기는 표식 없음 |

위 내용은 저장소 소스를 읽어 확인했다. 실제 Rhino에서 MCP로 만든 파일로는 시험하지 않았다. 표식이 없는 서버로 만든 모델은 이름, 번호, 좌표 같은 약한 정황만 남으므로 Rhino 쪽은 "못 찾음"이 흔하다.

`UserDictionary`는 rhino3dm으로 읽을 수 없어 바이트 검색에만 걸린다.

## 3D 생성 서비스 (GLB)

| 서비스 | `asset.generator` | 이름 |
|---|---|---|
| Tripo | `https://tripo3d.ai` | `tripo_node_<uuid>`, `tripo_mesh_<uuid>` |
| Meshy | `libmeshy`, `meshy-scene`, `pygltflib@…` | 파일 이름 `Meshy_AI_…`, 이미지 `base_color`, `metallic_roughness` |
| Hyper3D Rodin | `Khronos glTF Blender I/O …` | 노드·메시·재질 모두 `model`, 이미지 `texture_metallic-texture_roughness` |
| TRELLIS, Hunyuan3D-2 공개 코드 | `https://github.com/mikedh/trimesh` | `world`, `geometry_0` |

공개 저장소에 올라온 샘플과 소스로 확인했다(Tripo 5개, Meshy 15개, Rodin 7개, 나머지 2개씩). trimesh와 pygltflib는 일반 변환 스크립트도 쓴다. Blender나 다른 프로그램에서 다시 내보내면 대부분 사라진다.

## 세션 기록 대조

Claude Code(`~/.claude/projects`)와 Codex(`~/.codex/sessions`, `archived_sessions`)의 `.jsonl`, `.jsonl.zst`를 읽는다. 도구 호출 안의 코드에 이름이 있고, 그 줄에 시각이 있고, 저장보다 앞설 때만 센다. 저장 전 24시간 안이면 연결로, 그보다 오래되면 "이전 버전일 수 있음"으로 낮춘다.

첫 판은 압축 기록을 건너뛰고 시각 없는 줄도 세어서, 실제 제품 파일 하나에서 엉뚱한 세션을 "강함"으로 냈다. 고친 뒤에는 실제로 만든 세션이 1순위로 나왔다. 확인한 실제 파일은 이 하나다.

세션이 이전 버전의 스크립트를 `cp`로 복사해 조금만 고쳤다면 이름 대부분이 기록의 도구 호출에 다시 나타나지 않는다. 그래서 만든 세션의 일치 수가 예전 세션보다 적을 수 있다.

## 시험한 것과 하지 않은 것

- Blender 5.2.2에 들어 있는 사람이 만든 `.blend` 20개: 19개는 스크립트 정황 0점. Storyboarding 템플릿 하나가 카메라 위치가 정수라 2점(약함)이었다. 대부분 브러시와 노드 파일이라 캐릭터나 피규어 대조군은 아니다.
- 스크립트로 만든 실제 제품 모델 17개: 모두 "강함". 같은 작업에서 나온 파일들이라 서로 독립된 표본이 아니다.
- 사람이 손으로 만든 피규어, 실제 생성 서비스의 메시, Rhino가 저장한 파일: 시험하지 않았다. 그래서 오탐률과 검출률은 모른다.
- 연결 구조가 같고 좌표만 흔든 메시(난수 스크립트)는 따로 찾지 않는다.
- 생성형 메시 기준값(삼각형 99 %, UV 분할 1.6, 모서리 변동계수 0.5)은 어림값이다.
- STL, OBJ, FBX, STEP은 지원하지 않는다. STL에는 이름도 재질도 없어 남는 흔적이 거의 없다.
