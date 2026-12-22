"""Draw the README pictures from the test files. Needs matplotlib, Pillow and Blender.

    python docs/make_figures.py WORK_DIR

Builds the .blend test files in WORK_DIR, runs scripts/detect.py on them, renders
them with docs/render_fixtures.py, and writes docs/images/*.en.png and *.ko.png.
The numbers are read from the JSON files that these two steps write.
"""
import json
import os
import subprocess
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import detect  # noqa: E402
import rules  # noqa: E402

OUT = os.path.join(ROOT, "docs", "images")
INK, GRAY, LINE, WASH = "#191919", "#666666", "#d9d9d9", "#f5f5f5"
BLUE, ORANGE, AQUA, YELLOW, VIOLET = "#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2"
SCENES = ["scripted_scene", "hand_like", "mcp_env", "generated_like"]
plt.rcParams.update({"font.family": ["Helvetica Neue", "Apple SD Gothic Neo", "Arial", "NanumGothic", "DejaVu Sans"],
                     "font.size": 11, "text.color": INK, "axes.labelcolor": GRAY, "xtick.color": GRAY,
                     "ytick.color": INK, "axes.edgecolor": LINE, "savefig.facecolor": "white"})


def build(work):
    """Test files -> facts and trace JSON -> renders."""
    blender = detect.find_blender()
    run = lambda *cmd: subprocess.run(cmd, check=True, capture_output=True)
    run(blender, "-b", "--factory-startup", "--python", os.path.join(ROOT, "tests", "make_fixtures_blender.py"), "--", work)
    names = SCENES + ["script_key"]
    run(sys.executable, os.path.join(ROOT, "scripts", "detect.py"), *[os.path.join(work, n + ".blend") for n in names], "--out", work)
    for name in SCENES:
        run(blender, "-b", "--factory-startup", "--disable-autoexec", os.path.join(work, name + ".blend"),
            "--python", os.path.join(ROOT, "docs", "render_fixtures.py"), "--", os.path.join(work, name + ".png"))
    return {n: [json.load(open(os.path.join(work, "%s.blend.%s.json" % (n, k)), encoding="utf-8")) for k in ("facts", "trace")]
            for n in names}


def save(fig, name, lang):
    path = os.path.join(OUT, "%s.%s.png" % (name, lang))
    fig.savefig(path, dpi=160)
    plt.close(fig)
    im = Image.open(path).convert("RGB")
    (im if name == "test-files" else im.quantize(256)).save(path, optimize=True)  # flat colors only in the others


def test_files(data, work, lang):
    en = lang == "en"
    fig, axes = plt.subplots(1, 4, figsize=(10, 3.85))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.25, wspace=0.05)
    for ax, name in zip(axes, SCENES):
        facts, v = data[name][0], data[name][1]["verdict"]
        im = Image.open(os.path.join(work, name + ".png"))
        im = im.crop(im.getbbox())
        side = max(im.size)
        tile = Image.new("RGBA", (side + 80, side + 80), WASH)
        tile.paste(im, ((side + 80 - im.width) // 2, (side + 80 - im.height) // 2), im)
        ax.imshow(tile)
        ax.axis("off")
        ax.set_title(name + ".blend", fontsize=11, fontweight="bold")
        lines = []
        if v["scripted_points"] >= 5:
            lines.append(("Script evidence: strong (%d points)" if en else "스크립트 정황 강함 (%d점)") % v["scripted_points"])
        if v["direct"] >= 2:
            lines.append("Direct trace: asset fetched\nby the MCP add-on" if en else "직접 흔적: MCP 애드온이\n내려받은 에셋")
        if v["env"]:
            lines.append("Environment: add-on was on" if en else "환경 흔적: 애드온이 켜져 있었음")
        if v["warnings"]:
            lines.append("Warning: key stored in the file" if en else "주의: 파일에 키가 들어 있음")
        if v["genmesh"]:
            lines.append(("Generator-like mesh: moderate\n(%s triangles; a scan looks the same)" if en else "생성형 메시 정황 보통\n(삼각형 %s개, 스캔도 형태가 같음)")
                         % format(facts["meshes"][0]["faces"], ","))
        if not lines:
            lines.append("Nothing found\n(not proof of hand work)" if en else "흔적을 찾지 못함\n(손 작업의 증거는 아님)")
        ax.text(0.5, -0.05, "\n".join(lines), transform=ax.transAxes, ha="center", va="top", fontsize=9.6, linespacing=1.45)
    save(fig, "test-files", lang)


def script_points(data, lang):
    en = lang == "en"
    label = {"blend.embedded_script": ("Stored script names the objects", "저장된 스크립트에 객체 이름이 있음"),
             "blend.round_transforms": ("Round transforms", "딱 떨어지는 변환값"),
             "blend.node_overlap": ("Nodes stacked at (0, 0)", "(0, 0)에 겹친 노드"),
             "blend.stock_primitives": ("Unmodified primitives", "고치지 않은 기본 도형"),
             "blend.typed_vertices": ("Round vertex coordinates", "딱 떨어지는 꼭짓점 좌표"),
             "blend.indexed_names": ("Loop-style names", "반복문 꼴의 번호 이름")}
    findings = data["scripted_scene"][1]["findings"]
    rows = [(label[f["id"]][0 if en else 1], f["strength"]) for f in findings if f["tier"] == "scripted"]
    rows.sort(key=lambda r: -r[1])
    n_style = sum(f["tier"] == "style" for f in findings)
    rows.append(("Style (%d findings, 1 point in all)" % n_style if en else "문체 (항목 %d개, 모두 합쳐 1점)" % n_style, 1))
    fig, ax = plt.subplots(figsize=(10, 3.9))
    fig.subplots_adjust(left=0.29, right=0.97, top=0.84, bottom=0.13)
    start = 0
    for i, (text, points) in enumerate(rows):
        ax.barh(i, points - 0.06, left=start + 0.03, height=0.55, color=GRAY if i == len(rows) - 1 else BLUE)
        ax.text(start + points + 0.12, i, "+%d" % points, va="center", fontsize=11)
        start += points
    assert start == data["scripted_scene"][1]["verdict"]["scripted_points"]
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.set_ylim(len(rows) - 0.4, -0.75)
    ax.set_xlim(0, 16)
    ax.set_xticks([0, 1, 3, 5, 10, 15])
    for x, text in ((1, ("weak", "약함")), (3, ("moderate", "보통")), (5, ("strong", "강함"))):
        ax.axvline(x, color=GRAY, lw=1.2, ls=(0, (5, 3)), zorder=0)
        ax.text(x + 0.08, -0.62, text[0 if en else 1], color=GRAY, fontsize=9.5, va="center")
    ax.tick_params(length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_xlabel("Points added up (not a probability)" if en else "더한 점수 (확률이 아님)")
    fig.text(0.02, 0.93, ("scripted_scene.blend: %d points" if en else "scripted_scene.blend: %d점") % start, fontsize=13, fontweight="bold")
    save(fig, "script-points", lang)


def round_values(data, work, lang):
    en = lang == "en"
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(10, 4.1), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.subplots_adjust(left=0.02, right=0.985, top=0.91, bottom=0.14, wspace=0.05)
    for row, (name, color) in enumerate((("scripted_scene", BLUE), ("hand_like", ORANGE))):
        gaps = [max(abs(v - round(v, 3)), 1e-10) for o in data[name][0]["objects"] if o["name"] not in rules.FACTORY_OBJECTS
                for v, default in [(x, 0) for x in o["location"]] + [(x, 1) for x in o["scale"]] if abs(v - default) > 1e-7]
        ax.scatter(gaps, [row + 0.32 * ((i * 0.618) % 1 - 0.5) for i in range(len(gaps))], s=42, color=color, edgecolor="white", lw=1, zorder=3)
        ax.text(5e-11, row - 0.36, name + ".blend", fontsize=10.5, va="center")
    ax.set_xscale("log")
    ax.set_xlim(4e-11, 2e-3)
    ax.axvline(2e-6, color=GRAY, lw=1.4, ls=(0, (6, 4)))
    ax.text(1.5e-6, 1.62, "round  ←" if en else "딱 떨어짐  ←", ha="right", color=GRAY, fontsize=10, va="center")
    ax.text(2.7e-6, 1.62, "→  not round" if en else "→  아님", color=GRAY, fontsize=10, va="center")
    ax.set_ylim(1.8, -0.6)
    ax.set_yticks([])
    ax.minorticks_off()
    ax.set_xticks([1e-10, 1e-8, 1e-6, 1e-4], ["0", "$10^{-8}$", "$10^{-6}$", "$10^{-4}$"])
    ax.grid(axis="x", color="#ececec", lw=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Distance to the nearest 0.001" if en else "가장 가까운 0.001 단위까지의 거리")
    ax.set_title("Location and scale values" if en else "위치와 크기 값", loc="left", fontsize=12, fontweight="bold")
    trees = [json.load(open(os.path.join(work, n + ".png.nodes.json")))[m] for n, m in (("scripted_scene", "Robot_Body_Mat"), ("hand_like", "Material.001"))]
    for i, (tree, color, title) in enumerate(zip(trees, (BLUE, ORANGE), ("scripted_scene.blend", "hand_like.blend"))):
        dx = i * 1500
        for k, (_, x, y) in enumerate(tree):
            bx.add_patch(Rectangle((dx + x, y - 110), 170, 110, fc=color, ec="white", lw=1.4, alpha=0.75, zorder=3 + k))
        bx.plot(dx, 0, "+", color=INK, ms=11, mew=1.6, zorder=30)
        bx.text(dx + 30, -205, "(0, 0)", fontsize=9.5, color=GRAY, va="center")
        note = ("%d nodes, all at (0, 0)" if en else "노드 %d개가 모두 (0, 0)") if i == 0 else ("%d nodes, spread out" if en else "노드 %d개가 흩어져 있음")
        bx.text(dx - (330 if i == 0 else 790), 540, title + "\n" + note % len(tree), fontsize=9.8, va="center", linespacing=1.5)
    bx.set_xlim(-400, 1850)
    bx.set_ylim(-420, 680)
    bx.set_xticks([])
    bx.set_yticks([])
    bx.set_title("Node positions in one material" if en else "재질 하나의 노드 위치", loc="left", fontsize=12, fontweight="bold")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    save(fig, "round-values", lang)


def evidence_rules(lang):
    """The rules of verdict() in scripts/rules.py, as a diagram."""
    en = lang == "en"
    rows = [
        (VIOLET, ("Session log", "세션 기록"), ("strongest finding", "가장 센 항목"), ("An LLM session here used the same names\nbefore the save. Find the save command.", "이 컴퓨터의 LLM 세션이 저장 전에 같은\n이름을 썼다. 저장 명령을 확인해야 한다.")),
        (VIOLET, ("Direct trace", "직접 흔적"), ("strongest finding", "가장 센 항목"), ("A tool's name or marker is in the file.\nA weak match is only a candidate.", "도구의 이름이나 표식이 파일에 있다.\n약한 일치는 후보로만 적는다.")),
        (AQUA, ("Environment", "환경 흔적"), ("present or not", "있음 / 없음"), ("An MCP add-on was on. It does not show\nthat an LLM made the content.", "MCP 애드온이 켜져 있었다. LLM이 내용을\n만들었다는 증거는 아니다.")),
        (AQUA, ("Writer", "저장 방식"), ("present or not", "있음 / 없음"), ("A code library wrote the file.", "코드 라이브러리가 파일을 썼다.")),
        (BLUE, ("Script evidence", "스크립트 정황"), ("points added up\n1–2 · 3–4 · 5 or more", "점수를 더함\n1~2 · 3~4 · 5 이상"), ("Code built the scene: weak, moderate or strong.\nIt does not show who wrote the code.", "코드로 만든 장면: 약함, 보통, 강함.\n코드를 누가 썼는지는 알 수 없다.")),
        (GRAY, ("Style", "문체"), ("+1, only beside\nscript evidence", "스크립트 정황이\n있을 때만 +1"), None),
        (YELLOW, ("Generator-like mesh", "생성형 메시"), ("strongest finding", "가장 센 항목"), ("The mesh looks like text/image-to-3D output.\nA scan looks the same.", "텍스트/이미지→3D 출력과 비슷하다.\n스캔도 형태가 같다.")),
        (GRAY, ("Context · Warning", "참고 · 주의"), ("not scored", "점수에 넣지 않음"), ("Context stays in the report. A warning, such as a\nstored API key, is repeated next to the verdict.", "참고는 보고서에만 적는다. 파일에 든 API 키 같은\n주의는 판정 옆에도 적는다.")),
    ]
    i = 0 if en else 1
    fig, ax = plt.subplots(figsize=(10, 6.3))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    for x, text in ((3, ("Group of findings", "항목 묶음")), (31.5, ("How it counts", "세는 방법")), (56, ("What the verdict may say", "판정에서 말할 수 있는 것"))):
        ax.text(x, 96, text[i], fontsize=12, fontweight="bold", va="center")
    ys = [87 - 10.1 * k for k in range(len(rows))]
    box = lambda x, y, w, fc: ax.add_patch(FancyBboxPatch((x, y - 3.8), w, 7.6, boxstyle="round,pad=0,rounding_size=1.1", mutation_aspect=1.6, fc=fc, ec=LINE, lw=1))
    arrow = lambda a, b: ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=11, color="#8a8a8a", lw=1.2, shrinkA=0, shrinkB=0))
    for (color, name, how, says), y in zip(rows, ys):
        box(3, y, 23, "white")
        ax.add_patch(Rectangle((4.2, y - 2.3), 0.9, 4.6, color=color, lw=0))
        ax.text(6.4, y, name[i], va="center", fontsize=11.3)
        arrow((26, y), (31, y))
        box(31.5, y, 19, WASH)
        ax.text(41, y, how[i], va="center", ha="center", fontsize=9.6, linespacing=1.35)
        if says:
            arrow((50.5, y), (55.5, y))
            box(56, y, 41, "white")
            ax.text(57.6, y, says[i], va="center", fontsize=9.6, linespacing=1.35)
        else:
            arrow((50.5, y), (62, y + 6.1))
    ax.add_patch(FancyBboxPatch((3, 2.2), 94, 6.2, boxstyle="round,pad=0,rounding_size=1.1", mutation_aspect=1.6, fc="#fff4ec", ec="#f3b795", lw=1))
    ax.text(50, 5.3, ("Never in the verdict: an AI percentage, “an LLM made this”, or “a person made this”.",
                      "판정에 절대 나오지 않는 말: AI 몇 %, “LLM이 만들었다”, “사람이 만들었다”.")[i], ha="center", va="center", fontsize=11)
    save(fig, "evidence-rules", lang)


if __name__ == "__main__":
    work_dir = os.path.abspath(sys.argv[1])
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    results = build(work_dir)
    for language in ("en", "ko"):
        test_files(results, work_dir, language)
        script_points(results, language)
        round_values(results, work_dir, language)
        evidence_rules(language)
