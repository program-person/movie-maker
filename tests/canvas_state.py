"""canvas の状態の計算（canvas.state）が DESIGN.md 5.3 どおりかの確認。python3 tests/canvas_state.py

フォントも声も使わない（計算だけ）。cue の時刻は 0秒・10秒・20秒とする。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pydantic import TypeAdapter  # noqa: E402
import canvas  # noqa: E402
import draw  # noqa: E402
from schema import Element  # noqa: E402

CUES = [0.0, 10.0, 20.0]
EL = TypeAdapter(Element)


def el(**kw):
    base = {"id": "a", "kind": "circle", "cx": 540, "cy": 600, "r": 40, "fill": "acc"}
    return EL.validate_python({**base, **kw})


def st(e, t):
    s = canvas.state(e, t, CUES)
    return None if s is None else {k: round(v, 6) for k, v in vars(s).items()}


def S(opacity=1.0, dx=0.0, dy=0.0, scale=1.0, grow=1.0):
    return {"opacity": opacity, "dx": dx, "dy": dy, "scale": scale, "grow": grow}


ENTER = el(enter={"cue": 0, "delay": 1, "dur": 2, "ease": "linear", "from": {"opacity": 0, "dy": 40}})
POP = el(enter={"cue": 1, "dur": 0, "from": {"opacity": 0, "scale": 0.5}})
MULTI = el(enter={"cue": 0, "dur": 0.5, "ease": "linear"},
           moves=[{"cue": 1, "dur": 1, "ease": "linear", "to": {"dy": -200, "scale": 0.8}},
                  {"cue": 2, "dur": 1, "ease": "linear", "to": {"opacity": 0.5}}],
           exit={"cue": 2, "delay": 2, "dur": 1, "ease": "linear", "to": {"dx": 100}})
NOTO = el(enter={"cue": 0, "dur": 0}, exit={"cue": 1, "dur": 1})              # exit の to を書かない
BACK = el(enter={"cue": 0, "dur": 1, "ease": "back", "from": {"opacity": 0, "scale": 0.5}})
SHRINK = el(enter={"cue": 0, "dur": 0},
            moves=[{"cue": 1, "dur": 1, "ease": "back", "to": {"scale": 0.2, "opacity": 0}}])

# (名前, 実際の値, 期待する値)。期待が関数なら、それが True になること
CASES = [
    # enter：開始前・開始ちょうど・途中・終わりちょうど・終わったあと
    ("開始前は描かない", st(ENTER, 0.999), None),
    ("開始ちょうどは動く前（from の状態）", st(ENTER, 1.0), S(0, 0, 40, 1, 0)),
    ("途中は補間（linear で半分）", st(ENTER, 2.0), S(0.5, 0, 20, 1, 0.5)),
    ("終わりちょうどは動いたあと（基準の状態）", st(ENTER, 3.0), S()),
    ("終わったあとは基準の状態", st(ENTER, 9.0), S()),
    # dur 0
    ("dur 0：開始前は描かない", st(POP, 9.999), None),
    ("dur 0：開始ちょうどで切り替わる", st(POP, 10.0), S()),
    # moves が複数・to の省略は直前を引き継ぐ
    ("moves[0] の開始ちょうどは動く前", st(MULTI, 10.0), S()),
    ("moves[0] の途中", st(MULTI, 10.5), S(1, 0, -100, 0.9)),
    ("moves[0] の終わりちょうど", st(MULTI, 11.0), S(1, 0, -200, 0.8)),
    ("moves[1] の途中：dy と scale は直前を引き継ぐ", st(MULTI, 20.5), S(0.75, 0, -200, 0.8)),
    ("moves[1] のあと", st(MULTI, 21.5), S(0.5, 0, -200, 0.8)),
    ("exit の途中：opacity も直前を引き継ぐ", st(MULTI, 22.5), S(0.5, 50, -200, 0.8)),
    ("exit の終わりちょうどは描かない", st(MULTI, 23.0), None),
    ("exit のあとは描かない", st(MULTI, 50.0), None),
    ("exit の to を省略：途中も直前の状態のまま", st(NOTO, 10.5), S()),
    ("exit の to を省略：終わりで消える", st(NOTO, 11.0), None),
    # back の行き過ぎ
    ("back：途中で scale が 1 を越える", st(BACK, 0.7), lambda s: s["scale"] > 1.0),
    ("back：opacity は 1 に収める", st(BACK, 0.7), lambda s: s["opacity"] == 1.0),
    ("back：伸び具合は 1 に収める", st(BACK, 0.7), lambda s: s["grow"] == 1.0),
    ("back：終わりちょうどで基準に戻る", st(BACK, 1.0), S()),
    ("back：scale の下限 0.2", st(SHRINK, 10.7), lambda s: s["scale"] == 0.2),
    ("back：opacity の下限 0", st(SHRINK, 10.7), lambda s: s["opacity"] == 0.0),
    # イージングと伸びる表示
    ("out は既存の draw.ease と同じ", [round(canvas.eased("out", x / 10), 9) for x in range(11)],
     [round(draw.ease(x / 10), 9) for x in range(11)]),
    ("どのイージングも 0→0、1→1", [(round(canvas.eased(n, 0), 9), round(canvas.eased(n, 1), 9)) for n in canvas.EASES],
     [(0, 1)] * len(canvas.EASES)),
    ("count の途中", canvas.count_text(EL.validate_python(
        {"id": "c", "kind": "text", "x": 0, "y": 0, "size": 40, "count": {"to": 66.4, "decimals": 1, "suffix": "%"},
         "enter": {"cue": 0}}).count, 0.5), "33.2%"),
    ("count は to を越えない", canvas.count_text(EL.validate_python(
        {"id": "c", "kind": "text", "x": 0, "y": 0, "size": 40, "count": {"from": 10, "to": 1234567, "comma": True,
         "prefix": "約"}, "enter": {"cue": 0}}).count, 1.2), "約1,234,567"),
    ("line は始点から全長の割合だけ引く", canvas._cut([(0, 0), (100, 0), (100, 100)], 0.75), [(0, 0), (100, 0), (100, 50.0)]),
    ("line の伸び具合は 1 を越えない", canvas._cut([(0, 0), (100, 0)], 1.3), [(0, 0), (100, 0)]),
]

ng = 0
for name, got, want in CASES:
    ok = want(got) if callable(want) else got == want
    if ok:
        print(f"[OK] {name}")
    else:
        ng += 1
        print(f"[NG] {name}: {got}（期待 {'条件' if callable(want) else want}）")
print(f"{len(CASES) - ng}/{len(CASES)} 件が期待どおり")
sys.exit(1 if ng else 0)
