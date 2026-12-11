"""わざと壊した台本がスキーマで弾かれるかの確認。python3 tests/schema_negative.py"""
import copy, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pydantic import ValidationError  # noqa: E402
from schema import Script  # noqa: E402

base = json.loads((ROOT / "samples/opus55_full.json").read_text(encoding="utf-8"))
Script.model_validate(base)
cbase = json.loads((ROOT / "samples/canvas_demo.json").read_text(encoding="utf-8"))
Script.model_validate(cbase)
S = lambda d, i: d["scenes"][i]      # 0 hook, 1 tier, 2 bars, 3 price, 4 cards, 5-7 list, 8 end

CASES = [
    # --- ステップ1からある分 ---
    ("未知の型", lambda d: S(d, 0).update(type="chart")),
    ("キーの打ち間違い", lambda d: S(d, 7)["items"][0].update(nte="x")),
    ("list の cue が範囲外", lambda d: S(d, 7)["items"][2].update(cue=4)),
    ("hook の ask.cue 範囲外", lambda d: S(d, 0)["ask"].update(cue=2)),
    ("出典なし", lambda d: d["meta"].update(sources=[])),
    ("URL不正", lambda d: d["meta"]["sources"][0].update(url="anthropic.com")),
    ("speak 欠落", lambda d: S(d, 0)["lines"][0].pop("speak")),
    ("番号の形式", lambda d: S(d, 7).update(num="7")),
    ("list 項目4つ", lambda d: S(d, 7)["items"].append({"main": "x", "cue": 0})),
    ("空文字の字幕", lambda d: S(d, 0)["lines"][1].update(text="")),
    ("cue が負", lambda d: S(d, 7)["items"][0].update(cue=-1)),
    # --- ステップ3で追加 ---
    ("delay が負", lambda d: S(d, 1)["tiers"][1].update(delay=-0.1)),
    ("delay が大きすぎ", lambda d: S(d, 8)["items"][1].update(delay=6)),
    ("色名の間違い", lambda d: S(d, 1)["tiers"][0].update(color="orange")),
    ("tier が1段", lambda d: S(d, 1).update(tiers=S(d, 1)["tiers"][:1])),
    ("bars の値の個数違い", lambda d: S(d, 2)["rows"][0].update(values=[1, 2])),
    ("bars の値が max 超え", lambda d: S(d, 2)["rows"][1].update(values=[1, 2, 101])),
    ("price の note.cue 範囲外", lambda d: S(d, 3)["note"].update(cue=4)),
    ("price の summary 3行", lambda d: S(d, 3)["summary"].update(lines=["a", "b", "c"])),
    ("cards 3枚", lambda d: S(d, 4)["items"].append(S(d, 4)["items"][0])),
    ("end の y が字幕枠に入る", lambda d: S(d, 8)["items"][0].update(y=1300)),
    # --- ステップ4で追加 ---
    ("空白だけの字幕", lambda d: S(d, 0)["lines"][0].update(text=" ")),
    ("全角スペースだけの speak", lambda d: S(d, 0)["lines"][0].update(speak="\u3000")),
    ("改行だけの main", lambda d: S(d, 5)["items"][0].update(main="\n")),
    ("リスト内の空白（hook.title）", lambda d: S(d, 0).update(title=["Claude", "  "])),
    ("空白だけのクレジット", lambda d: d["meta"].update(credit=" ")),
]

# canvas（DESIGN.md 5章）。canvas_demo.json を壊す
E = lambda d, i, k: d["scenes"][i]["elements"][k]   # 0 流れ図（1 ask, 2 ask_t, 4 draft）、1 リング（1 gauge, 2 rate）
CANVAS = [
    ("同じ cue の中で動きが重なる", lambda d: E(d, 1, 1)["exit"].update(delay=0.5)),
    ("動きの cue が前の動きより小さい", lambda d: E(d, 0, 4)["moves"][0].update(cue=0)),
    ("text と count の両方", lambda d: E(d, 1, 2).update(text="66.4%")),
    ("text も count もない", lambda d: E(d, 0, 2).pop("text")),
    ("ring の width > r", lambda d: E(d, 1, 1).update(width=300)),
    ("部品の id が重複", lambda d: E(d, 0, 2).update(id="ask")),
    ("id の形式違い", lambda d: E(d, 0, 1).update(id="Ask-1")),
    ("rect に fill も outline もない", lambda d: [E(d, 0, 1).pop(k) for k in ("fill", "outline")]),
    ("未知の kind", lambda d: E(d, 0, 9).update(kind="triangle")),
    ("座標が画面の外", lambda d: E(d, 0, 1).update(x=1200)),
    ("count の値が NaN", lambda d: E(d, 1, 2)["count"].update(to=float("nan"))),
    ("count の prefix が空文字", lambda d: E(d, 1, 2)["count"].update(prefix="")),
    ("色コードの直接指定", lambda d: E(d, 0, 1).update(fill="#ff0000")),
    ("enter の cue が範囲外", lambda d: E(d, 0, 6)["enter"].update(cue=3)),
    ("moves が4つ", lambda d: E(d, 1, 1)["moves"].extend([{"cue": 3, "delay": 2, "to": {"dx": 0}}] * 2)),
    ("moves の to が空", lambda d: E(d, 0, 4)["moves"][0].update(to={})),
    ("scale が下限 0.2 未満", lambda d: E(d, 0, 7)["enter"]["from"].update(scale=0.1)),
    ("line の点が1つ", lambda d: E(d, 0, 3).update(points=[[450, 530]])),
    ("num だけで title がない", lambda d: d["scenes"][0].pop("title")),
    ("部品が41個", lambda d: d["scenes"][1]["elements"].extend(
        [{**E(d, 1, 0), "id": f"x{k}"} for k in range(36)])),
]

ng = 0
for name, mutate, b in [(n, m, base) for n, m in CASES] + [(f"canvas：{n}", m, cbase) for n, m in CANVAS]:
    d = copy.deepcopy(b); mutate(d)
    try:
        Script.model_validate(d); print(f"[NG] {name}: 通ってしまった"); ng += 1
    except ValidationError as e:
        err = e.errors()[0]
        print(f"[OK] {name}: {'.'.join(map(str, err['loc']))} → {err['msg']}")
total = len(CASES) + len(CANVAS)
print(f"{total - ng}/{total} 件を弾いた")
sys.exit(1 if ng else 0)
