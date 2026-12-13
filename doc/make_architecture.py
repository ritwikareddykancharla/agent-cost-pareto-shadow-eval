"""Generates doc/architecture.excalidraw. Run from the repository root:

    python doc/make_architecture.py
    node ../scripts/excalidraw-render/render.mjs doc/architecture.excalidraw doc/architecture.svg

The .excalidraw file opens and edits at excalidraw.com; doc/architecture.svg is the rendered copy
shown in the README.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from excal import (  # noqa: E402
    BG_BLUE,
    BG_GRAY,
    BG_GREEN,
    BG_RED,
    BG_VIOLET,
    BG_YELLOW,
    RED,
    STROKE_BLUE,
    STROKE_GREEN,
    STROKE_VIOLET,
    STROKE_YELLOW,
    Diagram,
)

d = Diagram()
d.title(
    "agent-cost-pareto-shadow-eval: one task set and one grader, two studies",
    "Black arrows: data path.   Red dashed arrows: failure handling (throttling, spend cap, harness error).",
)

# row 1: failure handling
d.box("cap", 370, 110, 230, 90, "Spend >= cap: stop\nbefore the next episode", bg=BG_RED, stroke=RED, size=14)
d.box("harn", 700, 110, 230, 90, "Harness error: episode\nnot graded, rerun\non resume", bg=BG_RED, stroke=RED, size=14)
d.box(
    "thr",
    1030,
    110,
    230,
    90,
    "Throttling: backoff\nwith jitter, at most\n6 requests in flight",
    bg=BG_RED,
    stroke=RED,
    size=14,
)

# row 2: running configurations (Project 9)
d.box(
    "tasks",
    40,
    300,
    230,
    110,
    "WorkBench tasks\n138 = 2 per template\nseed 20261213\npinned commit, SHA-256",
    bg=BG_GRAY,
    size=14,
)
d.box(
    "grid",
    370,
    300,
    230,
    110,
    "Grid runner\n10 configurations\nx k runs per task\nresumable JSONL",
    bg=BG_GRAY,
    size=14,
)
d.box(
    "agent",
    700,
    300,
    230,
    110,
    "Agent loop\nConverse tool use\nWorkBench tools on\nsandbox tables",
    bg=BG_BLUE,
    stroke=STROKE_BLUE,
    size=14,
)
d.box(
    "bed",
    1030,
    280,
    230,
    150,
    "Amazon Bedrock\nus-west-2\n\nHaiku 5.5, Sonnet 5.5,\nQwen3-32B, Qwen3-235B,\nNova Lite",
    bg=BG_VIOLET,
    stroke=STROKE_VIOLET,
    size=14,
)

# row 3: grading and offline analysis
d.box(
    "pareto",
    40,
    520,
    230,
    90,
    "analyze_pareto.py\ntemplate bootstrap,\nfrontier, selection share",
    bg=BG_GREEN,
    stroke=STROKE_GREEN,
    size=14,
)
d.box(
    "raw",
    370,
    520,
    230,
    90,
    "bench/raw/*.jsonl\ncalls, tokens, cost,\nlatency, grade",
    bg=BG_YELLOW,
    stroke=STROKE_YELLOW,
    size=14,
)
d.box(
    "grader",
    700,
    520,
    230,
    90,
    "Grader (WorkBench)\nfinal table state vs\nexpected; side effects",
    bg=BG_BLUE,
    stroke=STROKE_BLUE,
    size=14,
)

# row 4: shadow evaluation (Project 10)
d.box(
    "res",
    40,
    740,
    230,
    100,
    "bench/results/*.json\nREADME tables\nui/data/",
    bg=BG_YELLOW,
    stroke=STROKE_YELLOW,
    size=14,
)
d.box(
    "det",
    370,
    740,
    230,
    100,
    "Detectors on pairs\nwhere one version failed:\nCUSUM, SPRT,\nnightly McNemar",
    bg=BG_GREEN,
    stroke=STROKE_GREEN,
    size=14,
)
d.box(
    "router",
    700,
    740,
    230,
    100,
    "Shadow router\nhash(request id): 5%\nto the candidate;\ntask drawn per request",
    bg=BG_GRAY,
    size=14,
)
d.box("arr", 1030, 740, 230, 100, "WildChat-1M timestamps\nshard 7, SHA-256\n27 days in order", bg=BG_GRAY, size=14)

# row 5: serving and the live run
d.box("api", 40, 940, 230, 90, "FastAPI service\nviewer at /, /select,\n/shadow/replay", bg=BG_GRAY, size=14)
d.box(
    "live",
    700,
    940,
    230,
    90,
    "Live shadow run\nboth versions called\non Bedrock, 200x time",
    bg=BG_BLUE,
    stroke=STROKE_BLUE,
    size=14,
)

# data path
d.arrow([(270, 355), (370, 355)], start="tasks", end="grid", label="tasks", label_at=(298, 330))
d.arrow([(600, 355), (700, 355)], start="grid", end="agent", label="episode", label_at=(620, 330))
d.arrow([(930, 355), (1030, 355)], start="agent", end="bed", label="Converse", label_at=(944, 330))
d.arrow([(815, 410), (815, 520)], start="agent", end="grader", label="tool calls", label_at=(827, 452))
d.arrow([(700, 565), (600, 565)], start="grader", end="raw", label="grade", label_at=(628, 540))
d.arrow([(440, 410), (440, 520)], start="grid", end="raw", label="append", label_at=(452, 452))
d.arrow([(370, 565), (270, 565)], start="raw", end="pareto", label="episodes", label_at=(284, 540))
d.arrow([(155, 610), (155, 740)], start="pareto", end="res", label="pareto.json", label_at=(167, 660))
d.arrow([(485, 610), (485, 740)], start="raw", end="det", label="recorded\noutcomes", label_at=(497, 650))
d.arrow([(1030, 790), (930, 790)], start="arr", end="router", label="arrivals", label_at=(948, 765))
d.arrow([(700, 790), (600, 790)], start="router", end="det", label="pairs", label_at=(632, 765))
d.arrow([(370, 790), (270, 790)], start="det", end="res", label="shadow.json", label_at=(262, 846))
d.arrow([(155, 840), (155, 940)], start="res", end="api", label="ui/data/", label_at=(167, 875))
d.arrow([(815, 840), (815, 940)], start="router", end="live", label="first 3 days", label_at=(827, 875))
d.arrow(
    [(930, 985), (1350, 985), (1350, 355), (1260, 355)],
    start="live",
    end="bed",
    label="incumbent and\ncandidate calls",
    label_at=(1362, 870),
)
d.arrow(
    [(700, 985), (540, 985), (540, 840)], start="live", end="det", label="CUSUM on\nlive pairs", label_at=(552, 890)
)

# failure handling
d.arrow(
    [(1090, 280), (1090, 200)], start="bed", end="thr", color=RED, dashed=True, label="throttled", label_at=(1010, 236)
)
d.arrow([(1200, 200), (1200, 280)], start="thr", end="bed", color=RED, dashed=True, label="retry", label_at=(1212, 236))
d.arrow(
    [(485, 300), (485, 200)], start="grid", end="cap", color=RED, dashed=True, label="cap reached", label_at=(497, 236)
)
d.arrow(
    [(815, 300), (815, 200)], start="agent", end="harn", color=RED, dashed=True, label="exception", label_at=(827, 236)
)

d.save("doc/architecture.excalidraw")
print("wrote doc/architecture.excalidraw")
