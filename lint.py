"""描画前チェック（声の合成も不要）

  python3 lint.py 台本.json      # build.py check / voice からも呼ばれる

エラー（止める）：画面の安全範囲からのはみ出し／本文と字幕枠の重なり／文字どうしの重なり／
                  文字がカードや枠の境界をまたぐ／表の文字がセルに入らない／折れ線の幅が足りない・年の間隔がずれている／
                  表・折れ線に、フォントにない文字がある
警告（表示だけ）：行頭禁則／speak に残った英字

描画関数は変えず、描画の受け口（ImageDraw）を「描いた位置を記録してから本物に渡す」記録係に差し替えて、
全要素が出そろった状態の位置を調べる。

canvas 型（DESIGN.md 5.6）は部品が動いたり消えたりするので、各部品の enter と moves が終わった時刻
（落ち着いた時刻）ごとに、その時刻に落ち着いて見えている部品を調べる。
- check / voice のとき：セリフを仮に1つ3秒とした時刻で調べる。部品1つで決まる判定（はみ出し・字幕枠）は
  エラー、2つの部品の関係で決まる判定（文字の重なり・枠またぎ）と cue をまたぐ動きの順番、
  シーンの最後より後に落ち着く動きは警告
- scene / all の描画の前（recheck）：合成済みの実際の長さで、すべてをエラーとして調べ直す
表と折れ線も、行や線がシーンの最後までに出そろうかを、同じように仮の長さ（警告）と実際の長さ（エラー）で調べる
"""
import re
import sys

from PIL import Image, ImageDraw

import canvas
import charts
import schema
from draw import W, H, BG, X0, X1, NO_HEAD, subtitle, header, credit
from scenes import RENDERERS

SAFE_X = (X0 - 10, X1 + 10)       # 字幕枠と同じ幅。右側は縦型SNSのボタン列を避ける
SAFE_Y = (150, 1580)              # 上端 150 は仮の値（上部タブを避ける目安・要検証）／1580 以降は何も置かない
SPEAK_OK = {"AI"}                 # そのままで正しく読まれると確認済みの英字
VOICE_CREDIT = "音声：VOICEVOX:ずんだもん"


class Recorder:
    """ImageDraw の代わりに渡す記録係。描いたものの外接矩形を items に残す
    items の1つ = (種類, (x0, y0, x1, y1), 文字列 or None, 円なら (cx, cy, r) それ以外は None)"""

    def __init__(self):
        self.real = ImageDraw.Draw(Image.new("RGB", (W, H), BG))
        self.items = []

    def text(self, xy, text, font=None, anchor=None, **kw):
        box = self.real.textbbox(xy, text, font=font, anchor=anchor)
        self.items.append(("text", box, text, None))

    def rectangle(self, box, **kw):
        self.items.append(("rect", tuple(box), None, None))

    def rounded_rectangle(self, box, **kw):
        self.items.append(("rect", tuple(box), None, None))

    # canvas の図形（DESIGN.md 5.6）
    @staticmethod
    def _circle(box):
        x0, y0, x1, y1 = box
        return ((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2)

    def ellipse(self, box, **kw):
        self.items.append(("ellipse", tuple(box), None, self._circle(box)))     # 円：中心と半径も残す

    def arc(self, box, start, end, **kw):
        self.items.append(("arc", tuple(box), None, self._circle(box)))         # ring：外側の円

    def line(self, xy, width=0, **kw):
        # 線の太さの半分だけ広げた範囲（矢じりは polygon で別に記録される）
        xs, ys, r = [p[0] for p in xy], [p[1] for p in xy], width / 2
        self.items.append(("line", (min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r), None, None))

    def polygon(self, xy, **kw):
        xs, ys = [p[0] for p in xy], [p[1] for p in xy]
        self.items.append(("polygon", (min(xs), min(ys), max(xs), max(ys)), None, None))


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(a, b):
    return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]


def _short(s, n=14):
    s = s.replace("\n", "⏎")
    return s if len(s) <= n else s[:n] + "…"


def lint_scene(script, s):
    """シーン s を調べて (errors, warnings) を返す"""
    sc = script.scenes[s]
    cr = sc.credit or script.meta.credit
    tag = f"scene {s}({sc.type})"
    errors, warns = [], []

    # 本文：cue を 0,1,2… とし、十分あとの時刻で描く（全要素が出そろい、棒も伸びきった状態）
    rec = Recorder()
    cues = [float(i) for i in range(len(sc.lines))]
    RENDERERS[sc.type](rec, 1e4, sc, cues, cr)
    credit_texts = {cr, VOICE_CREDIT}
    body = [it for it in rec.items if it[2] not in credit_texts]

    subs, sub_top = _subtitles(sc)

    # 1) 安全範囲
    for kind, (x0, y0, x1, y1), txt, _ in rec.items + [it for items in subs for it in items]:
        what = f"「{_short(txt)}」" if txt else "枠"
        if x0 < SAFE_X[0] or x1 > SAFE_X[1]:
            errors.append(f"{tag}: {what} が横にはみ出し（x {x0:.0f}〜{x1:.0f}、許容 {SAFE_X[0]}〜{SAFE_X[1]}）")
        if y0 < SAFE_Y[0] or y1 > SAFE_Y[1]:
            errors.append(f"{tag}: {what} が縦にはみ出し（y {y0:.0f}〜{y1:.0f}、許容 {SAFE_Y[0]}〜{SAFE_Y[1]}）")

    # 2) 本文と字幕枠（一番背の高い字幕の上端より下に本文が来たら重なり）
    for kind, box, txt, _ in body:
        if box[3] > sub_top:
            what = f"「{_short(txt)}」" if txt else "枠"
            errors.append(f"{tag}: {what} が字幕枠と重なる（下端 y {box[3]:.0f}、字幕枠の上端 {sub_top:.0f}）")

    # 3) 文字どうし
    texts = [it for it in body if it[0] == "text"]
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if _overlap(texts[i][1], texts[j][1]):
                errors.append(f"{tag}: 「{_short(texts[i][2])}」と「{_short(texts[j][2])}」が重なる")

    # 4) 文字が枠の境界をまたぐ（枠と重ならない、または枠の内側に収まる、のどちらかなら正常）
    rects = [it[1] for it in body if it[0] == "rect"]
    for kind, box, txt, _ in texts:
        for rb in rects:
            if _overlap(box, rb) and not _inside(box, rb):
                errors.append(f"{tag}: 「{_short(txt)}」が枠からはみ出す（文字 y {box[1]:.0f}〜{box[3]:.0f}／"
                              f"x {box[0]:.0f}〜{box[2]:.0f}、枠 y {rb[1]:.0f}〜{rb[3]:.0f}／x {rb[0]:.0f}〜{rb[2]:.0f}）")

    # 5) 表・折れ線：セルに入らない、グラフの幅が足りないなど
    errors += [f"{tag}: {m}" for m in charts.problems(sc)]

    # 6) 行頭禁則（描かれた各行の先頭。本文と字幕の両方）
    for kind, box, txt, _ in body + [it for items in subs for it in items]:
        if txt and txt[0] in NO_HEAD:
            warns.append(f"{tag}: 行頭に「{txt[0]}」がある行「{_short(txt)}」")

    # 7) speak の英字
    warns += _speak_warns(sc, tag)
    return errors, warns


def _subtitles(sc):
    """字幕を1行ずつ表示させて枠と文字を記録する。(行ごとの記録, 一番背の高い字幕枠の上端)"""
    subs = []
    for i in range(len(sc.lines)):
        r = Recorder()
        c = [10.0 * k for k in range(len(sc.lines))]
        subtitle(r, c[i], c, [1.0] * len(sc.lines), sc.lines, 0.0)
        subs.append(r.items)
    sub_top = min(it[1][1] for items in subs for it in items if it[0] == "rect")
    return subs, sub_top


def _speak_warns(sc, tag):
    """speak の英字（VOICEVOX はアルファベットを1文字ずつ読んだり崩れたりする）"""
    out = []
    for i, ln in enumerate(sc.lines):
        words = [w for w in re.findall(r"[A-Za-z]+", ln.speak) if w not in SPEAK_OK]
        if words:
            out.append(f"{tag}: lines[{i}].speak に英字 {words}（カタカナにするか、読みを kana.txt で確認）")
    return out


def _range_errors(what, box, where):
    """安全範囲からのはみ出し（横・縦）。(キーの末尾, 文) の列"""
    x0, y0, x1, y1 = box
    out = []
    if x0 < SAFE_X[0] or x1 > SAFE_X[1]:
        out.append(("x", f"{what} が横にはみ出し（x {x0:.0f}〜{x1:.0f}、許容 {SAFE_X[0]}〜{SAFE_X[1]}）{where}"))
    if y0 < SAFE_Y[0] or y1 > SAFE_Y[1]:
        out.append(("y", f"{what} が縦にはみ出し（y {y0:.0f}〜{y1:.0f}、許容 {SAFE_Y[0]}〜{SAFE_Y[1]}）{where}"))
    return out


# ---------- canvas（DESIGN.md 5.6） ----------
SHAPE_NAME = {"rect": "四角", "ellipse": "円", "line": "線", "polygon": "矢じり", "arc": "リング"}
HEAD = "見出し"           # 見出し（num と title、下線）を部品と並べて調べるときの名前


def _who(eid):
    """エラー文で部品を指す言い方（見出しは部品ではないので「部品」を付けない）"""
    return HEAD if eid == HEAD else f"部品 {eid}"


def _frame_name(rid):
    return "見出しの線" if rid == HEAD else rid


def _begin(m, cues):
    return cues[m.cue] + m.delay


def _end(m, cues):
    return cues[m.cue] + m.delay + m.dur


def settle_times(sc, cues):
    """落ち着いた時刻：各部品の enter と各 moves が終わった瞬間（小さい順、同じ時刻は1つ）"""
    ts = {_end(m, cues) for el in sc.elements for m in [el.enter, *el.moves]}
    return sorted(ts)


def _settled(el, t, cues):
    """時刻 t に el が落ち着いて見えているか：enter が終わっていて、moves の途中でも、消え始めたあとでもない。
    開始・終わりちょうどは動きの外とみなす（5.3 の境界の決まりと同じ）"""
    eps = schema.MOVE_EPS
    if t < _end(el.enter, cues) - eps:
        return False
    if any(_begin(m, cues) + eps < t < _end(m, cues) - eps for m in el.moves):
        return False
    if el.exit is not None and t > _begin(el.exit, cues) + eps:
        return False
    return True


def _circle_overlap(box, c):
    """文字の矩形と円（中心と半径）が重なるか"""
    cx, cy, r = c
    nx, ny = min(max(cx, box[0]), box[2]), min(max(cy, box[1]), box[3])   # 矩形の中で中心に一番近い点
    return (nx - cx) ** 2 + (ny - cy) ** 2 < r * r


def _circle_inside(box, c):
    """文字の矩形が円の内側に収まるか（4つの角がすべて円の中）"""
    cx, cy, r = c
    return all((x - cx) ** 2 + (y - cy) ** 2 <= r * r for x in (box[0], box[2]) for y in (box[1], box[3]))


def lint_canvas(script, s, sc_t, final):
    """canvas のシーン s を、タイムライン sc_t（build.make_timeline の1シーン分。cue の時刻と長さ）で調べて
    (errors, warnings) を返す。
    final=False は声を作る前（仮の長さ）：声の長さで結果が変わる判定（2つの部品の関係、cue をまたぐ順番、
    シーンの最後との前後）は警告にとどめる。final=True は描画の前（実際の長さ）：すべてエラー"""
    from build import SHEET_TAIL          # sheet の最後のコマと同じ（build は lint を使うので、ここで読み込む）
    sc = script.scenes[s]
    cues = sc_t["cues"]
    cr = sc.credit or script.meta.credit
    tag = f"scene {s}(canvas)"
    pair = {}                 # 声の長さで変わるもの（2つの部品の関係・順番・シーンの最後との前後）：キー → 文
    single = {}               # 部品1つで決まるもの
    warns = {}

    # 見出しとクレジットは動かないので、十分あとの時刻で1回だけ記録する
    fixed = Recorder()
    if sc.num is not None:
        header(fixed, 1e4, sc.num, sc.title)
    credit_rec = Recorder()
    credit(credit_rec, cr)
    head = [(HEAD, it) for it in fixed.items]
    subs, sub_top = _subtitles(sc)
    sub_items = [it for items in subs for it in items]

    for kind, box, txt, _ in fixed.items + credit_rec.items + sub_items:
        what = f"「{_short(txt)}」" if txt else "枠"
        for k, m in _range_errors(what, box, ""):
            single[("fixed", what, k)] = f"{tag}: {m}"
    for kind, box, txt, _ in fixed.items:
        if box[3] > sub_top:
            what = f"「{_short(txt)}」" if txt else "見出しの線"
            single[("fixed-sub", what)] = f"{tag}: {what} が字幕枠と重なる（下端 y {box[3]:.0f}、字幕枠の上端 {sub_top:.0f}）"
    # 見出しの中どうし（num・title・下線）は声の長さに関係ないので、仮の長さのときからエラーにする
    htexts = [it for it in fixed.items if it[0] == "text"]
    for i in range(len(htexts)):
        for j in range(i + 1, len(htexts)):
            if _overlap(htexts[i][1], htexts[j][1]):
                single[("head-text", i, j)] = f"{tag}: 見出しの「{_short(htexts[i][2])}」と「{_short(htexts[j][2])}」が重なる"
    for _, box, txt, _ in htexts:
        for _, rb, _, _ in (it for it in fixed.items if it[0] == "rect"):
            if _overlap(box, rb) and not _inside(box, rb):
                single[("head-line", txt)] = (f"{tag}: 見出しの「{_short(txt)}」が見出しの線にかかる（文字 y {box[1]:.0f}〜{box[3]:.0f}、"
                                              f"線 y {rb[1]:.0f}〜{rb[3]:.0f}）")
    # 行頭禁則：見出しと字幕（部品の文字は下で落ち着いた時刻ごとに調べる）
    for kind, box, txt, _ in fixed.items + sub_items:
        if txt and txt[0] in NO_HEAD:
            warns.setdefault(("head-fixed", txt), f"{tag}: 行頭に「{txt[0]}」がある行「{_short(txt)}」")

    # 1) 動きの順番：前の動きが終わってから次が始まる（cue が違う場合はここで初めて分かる）
    for el in sc.elements:
        ms = el.motions()
        for (pn, p), (nn, n) in zip(ms, ms[1:]):
            if _begin(n, cues) + schema.MOVE_EPS < _end(p, cues):
                pair[("order", el.id, nn)] = (f"{tag} の部品 {el.id}: {nn} が前の {pn} の終わる前に始まる"
                                               f"（{pn} の終わり {_end(p, cues):.2f}秒、{nn} の開始 {_begin(n, cues):.2f}秒）")

    # 2) シーンの最後（長さ − 0.3 秒、sheet の最後のコマ）より後に落ち着く動き。落ち着いた姿が映らず、
    #    sheet でも最後のコマに寄せられて気づけない。exit は消える途中でシーンが終わってもよいので調べない
    last = sc_t["len"] - SHEET_TAIL
    for el in sc.elements:
        for name, m in [("enter", el.enter)] + [(f"moves[{i}]", mv) for i, mv in enumerate(el.moves)]:
            if _end(m, cues) > last + schema.MOVE_EPS:
                pair[("late", el.id)] = (f"{tag} の部品 {el.id}: {name} の終わり {_end(m, cues):.2f}秒 がシーンの最後"
                                        f"（{last:.2f}秒 = 長さ {sc_t['len']:.2f}秒 − {SHEET_TAIL:g}秒）より後で、"
                                        f"落ち着いた姿が映らない")
                break                                   # 後の動きはもっと遅いので、最初の1つだけ

    # 3) 落ち着いた時刻ごとに、落ち着いて見えている部品を記録して調べる
    for t in settle_times(sc, cues):
        when = f"（{t:.2f}秒の時点）"
        shown = []                                  # (部品 id, item)
        for el in sc.elements:
            if not _settled(el, t, cues):
                continue
            st = canvas.state(el, t, cues)
            if st is None or st.opacity <= 0:       # 描かれない（render と同じ）
                continue
            rec = Recorder()
            canvas.DRAW[el.kind](rec, el, st)
            shown += [(el.id, it) for it in rec.items]

        for eid, (kind, box, txt, circ) in shown:
            what = f"「{_short(txt)}」" if txt else SHAPE_NAME[kind]
            for k, m in _range_errors(what, box, when):
                single.setdefault(("range", eid, k), f"{tag} の部品 {eid}: {m}")
            # 字幕枠：文字・四角・円（線とリングは安全範囲だけを調べる）
            if kind in ("text", "rect", "ellipse") and box[3] > sub_top:
                single.setdefault(("sub", eid), f"{tag} の部品 {eid}: {what} が字幕枠と重なる"
                                                f"（下端 y {box[3]:.0f}、字幕枠の上端 {sub_top:.0f}）{when}")
            # 行頭禁則（描かれた各行の先頭）
            if txt and txt[0] in NO_HEAD:
                warns.setdefault(("head", eid, txt), f"{tag} の部品 {eid}: 行頭に「{txt[0]}」がある行「{_short(txt)}」")

        texts = [(eid, it) for eid, it in head + shown if it[0] == "text"]
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                (ea, a), (eb, b) = texts[i], texts[j]
                if ea != eb and _overlap(a[1], b[1]):      # 見出しの中どうしは上で調べた
                    key = ("text", *sorted([ea, eb]))
                    pair.setdefault(key, f"{tag} の{_who(ea)} と {eb}: 「{_short(a[2])}」と「{_short(b[2])}」が重なる{when}")
        rects = [(eid, it) for eid, it in head + shown if it[0] == "rect"]
        circles = [(eid, it) for eid, it in shown if it[0] == "ellipse"]
        for eid, (_, box, txt, _) in texts:
            for rid, (_, rb, _, _) in rects:
                if eid == rid == HEAD:                   # 見出しの中どうしは上で調べた
                    continue
                if _overlap(box, rb) and not _inside(box, rb):
                    pair.setdefault(("rect", eid, rid),
                                    f"{tag} の{_who(eid)}: 「{_short(txt)}」が {_frame_name(rid)} の枠からはみ出す（文字 y {box[1]:.0f}〜{box[3]:.0f}／"
                                    f"x {box[0]:.0f}〜{box[2]:.0f}、枠 y {rb[1]:.0f}〜{rb[3]:.0f}／x {rb[0]:.0f}〜{rb[2]:.0f}）{when}")
            for cid, (_, _, _, c) in circles:
                if _circle_overlap(box, c) and not _circle_inside(box, c):
                    pair.setdefault(("circle", eid, cid),
                                    f"{tag} の{_who(eid)}: 「{_short(txt)}」が {cid} の円周をまたぐ（文字 y {box[1]:.0f}〜{box[3]:.0f}／"
                                    f"x {box[0]:.0f}〜{box[2]:.0f}、円 中心 ({c[0]:.0f}, {c[1]:.0f}) 半径 {c[2]:.0f}）{when}")

    errors = list(single.values())
    w = list(warns.values())
    if final:
        errors += list(pair.values())
    else:
        w += [f"{m}（仮の長さでの判定。実際の声の長さで描画の前に調べ直す）" for m in pair.values()]
    return errors, w + _speak_warns(sc, tag)


def _late(s, sc, sc_t):
    """表・折れ線で、シーンの最後（sheet の最後のコマ）までに出そろわない行や線（ほかの型なら空）"""
    from build import SHEET_TAIL
    return [f"scene {s}({sc.type}): {m}" for m in charts.late(sc, sc_t, SHEET_TAIL)]


def recheck(script, tl):
    """描画の前の再チェック（DESIGN.md 5.6）：合成済みの実際の長さ（tl は build.make_timeline の結果）で
    canvas のシーンをすべてエラーとして調べ直す。表と折れ線は、シーンの最後までに出そろうかだけを調べる。
    ほかの7型は調べない"""
    errors = []
    for s, sc in enumerate(script.scenes):
        if sc.type == "canvas":
            errors += lint_canvas(script, s, tl[s], final=True)[0]
        else:
            errors += _late(s, sc, tl[s])
    return errors


def recheck_report(script, tl):
    errors = recheck(script, tl)
    for e in errors: print(f"[エラー] {e}")
    kinds = [sc.type for sc in script.scenes]
    done = "、".join(f"{k} {kinds.count(k)} シーン" for k in ("canvas", *charts.PROBLEMS) if k in kinds)
    if done:
        print(f"描画前の再チェック（実際の声の長さ・{done}）: エラー {len(errors)} 件")
    return not errors


def lint(script):
    """声を作る前のチェック。canvas・表・折れ線の時刻は、セリフを仮に1つ3秒として調べる"""
    tl = None
    if any(sc.type in ("canvas", *charts.PROBLEMS) for sc in script.scenes):
        from build import draft_timeline      # 要るときだけ（build は lint を使うので、ここで読み込む）
        tl, _ = draft_timeline(script)
    errors, warns = [], []
    for s, sc in enumerate(script.scenes):
        if sc.type == "canvas":
            e, w = lint_canvas(script, s, tl[s], final=False)
        else:
            e, w = lint_scene(script, s)
            if sc.type in charts.PROBLEMS:
                w += [f"{m}（仮の長さでの判定。実際の声の長さで描画の前に調べ直す）" for m in _late(s, sc, tl[s])]
        errors += e; warns += w
    return errors, warns


def report(script):
    """結果を表示し、エラーがあれば False"""
    errors, warns = lint(script)
    for w in warns: print(f"[警告] {w}")
    for e in errors: print(f"[エラー] {e}")
    print(f"lint: エラー {len(errors)} 件、警告 {len(warns)} 件")
    return not errors


if __name__ == "__main__":
    sys.exit(0 if report(schema.load(sys.argv[1])) else 1)
