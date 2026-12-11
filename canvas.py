"""canvas 型（DESIGN.md 5章）：部品の状態の計算と描画

state()  … 時刻 t の部品の状態（位置のずれ・大きさ・不透明度・伸び具合）。lint もこれだけを使えるように描画と分ける
render() … scenes.RENDERERS["canvas"]。state() の結果から描く

時刻の決まり（5.3）
- 動きの開始 = cues[cue] + delay、終わり = 開始 + dur
- 開始時刻ちょうどは動く前、終わる時刻ちょうどは動いたあと（dur 0 は開始時刻で切り替わる）
- enter の開始より前と、exit の終わり（ちょうどを含む）より後は描かない
"""
import math
from dataclasses import dataclass

from draw import BG, PALETTE, F, clamp, wrap, header, credit

BASE = {"opacity": 1.0, "dx": 0.0, "dy": 0.0, "scale": 1.0}
MIN_SCALE = 0.2
C1 = 1.70158                         # back の行き過ぎの強さ（一般的な easeOutBack の値）


def _out(x): return 1 - (1 - x) ** 3                 # draw.ease と同じ3次
def _in(x): return x ** 3
def _inout(x): return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2
def _back(x): return 1 + (C1 + 1) * (x - 1) ** 3 + C1 * (x - 1) ** 2   # 1 を少し越えてから 1 に戻る


EASES = {"out": _out, "in": _in, "inout": _inout, "linear": lambda x: x, "back": _back}


def eased(name, x):
    """x（0〜1 に収める）をイージングにかける。back だけは 0〜1 の外に出る"""
    return EASES[name](clamp(x))


@dataclass
class State:
    opacity: float      # 動きの opacity（0〜1 に収めた値。alpha は描くときに掛ける）
    dx: float
    dy: float
    scale: float        # 下限 0.2
    grow: float         # 伸び具合 0〜1（line・ring・count・rect の grow。enter の間に進む）


def _start(m, cues):
    return cues[m.cue] + m.delay


def _phase(m, t, cues):
    """動き m の進み：'before'（開始ちょうどを含む）／'after'（終わりちょうどを含む）／途中の (0〜1)"""
    s = _start(m, cues)
    if t >= s + m.dur:
        return "after"
    if t <= s:
        return "before"
    return (t - s) / m.dur


def _mix(a, b, e):
    return {k: a[k] + (b[k] - a[k]) * e for k in a}


def state(el, t, cues):
    """時刻 t の部品 el の状態。描かない時刻（enter の前・exit のあと）は None"""
    enter = el.enter
    if t < _start(enter, cues):
        return None
    if el.exit is not None and t >= _start(el.exit, cues) + el.exit.dur:
        return None

    before = {**BASE, **enter.from_.given()}
    p = _phase(enter, t, cues)
    if p == "before":
        cur, grow = before, 0.0
    elif p == "after":
        cur, grow = dict(BASE), 1.0
    else:
        e = eased(enter.ease, p)
        cur, grow = _mix(before, BASE, e), clamp(e)

    if p == "after":
        # moves と exit：書かなかった値は直前の状態を引き継ぐ
        steps = list(el.moves) + ([el.exit] if el.exit is not None else [])
        for m in steps:
            target = {**cur, **m.to.given()}
            q = _phase(m, t, cues)
            if q == "before":
                break
            if q == "after":
                cur = target
                continue
            cur = _mix(cur, target, eased(m.ease, q))
            break

    return State(opacity=clamp(cur["opacity"]), dx=cur["dx"], dy=cur["dy"],
                 scale=max(MIN_SCALE, cur["scale"]), grow=grow)


# ---------- 描画 ----------
def _rgba(name, a):
    return (*PALETTE[name], int(round(255 * clamp(a))))


def _blend(c, bg, a):
    """文字の半透明は背景の色へ混ぜて表す（文字は RGBA の透明度が効かないため。5.4）"""
    return tuple(int(bg[i] + (c[i] - bg[i]) * a) for i in range(3))


def count_text(c, g):
    """count の表示文字列。g は伸び具合（0〜1）"""
    g = clamp(g)
    # 端は値をそのまま使う（0.1→0.3 の 0.30000000000000004 のような小数の誤差を表示に出さない）
    v = c.to if g >= 1 else c.from_ if g <= 0 else c.from_ + (c.to - c.from_) * g
    s = f"{v:,.{c.decimals}f}" if c.comma else f"{v:.{c.decimals}f}"
    if s.startswith("-") and float(s.replace(",", "")) == 0:
        s = s[1:]                    # -0 を出さない
    return (c.prefix or "") + s + (c.suffix or "")


def text_lines(el, st):
    """描く行と、その大きさ。折り返しは draw.para と同じ（\\n で手動改行、maxw で折り返す）"""
    size = max(1, round(el.size * st.scale))
    font = F(size, el.bold)
    s = el.text if el.text is not None else count_text(el.count, st.grow)
    maxw = el.maxw * st.scale
    lines = [l for part in s.split("\n") for l in wrap(part, font, maxw)]
    return lines, font, size


def _text(d, el, st):
    lines, font, size = text_lines(el, st)
    lh = int(size * 1.35)
    h, v = el.anchor
    x, y = el.x + st.dx, el.y + st.dy
    bg = PALETTE[el.bg] if el.bg else BG
    fill = _blend(PALETTE[el.color], bg, st.opacity)
    n = len(lines)
    for k, l in enumerate(lines):
        if v == "t":                 # 上端揃え：1行目の上端が y（draw.para の "mt" と同じ並べ方）
            d.text((x, y + k * lh), l, font=font, fill=fill, anchor=h + "t")
        else:                        # 中央揃え：行のかたまりの真ん中が y
            d.text((x, y + (k - (n - 1) / 2) * lh), l, font=font, fill=fill, anchor=h + "m")


def _rect(d, el, st):
    s, a = st.scale, el.alpha * st.opacity
    cx, cy = el.x + el.w / 2 + st.dx, el.y + el.h / 2 + st.dy
    w, h = el.w * s, el.h * s
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    if el.grow == "x":               # 左端から右へ伸びる
        x1 = x0 + w * st.grow
    elif el.grow == "y":             # 下端から上へ伸びる
        y0 = y1 - h * st.grow
    if el.grow != "none" and st.grow <= 0:
        return
    kw = {}
    if el.fill:
        kw["fill"] = _rgba(el.fill, a)
    if el.outline:
        kw["outline"], kw["width"] = _rgba(el.outline, a), max(1, round(el.width * s))
    box = [x0, y0, x1, y1]
    r = el.radius * s
    if r >= 1:
        d.rounded_rectangle(box, radius=max(1, round(r)), **kw)
    else:
        d.rectangle(box, **kw)


def _circle(d, el, st):
    s, a = st.scale, el.alpha * st.opacity
    cx, cy, r = el.cx + st.dx, el.cy + st.dy, max(1.0, el.r * s)
    kw = {}
    if el.fill:
        kw["fill"] = _rgba(el.fill, a)
    if el.outline:
        kw["outline"], kw["width"] = _rgba(el.outline, a), max(1, round(el.width * s))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], **kw)


def line_points(el, st):
    """拡大の基準点（全部の点の平均）で拡大し、ずらした点の列"""
    mx = sum(p[0] for p in el.points) / len(el.points)
    my = sum(p[1] for p in el.points) / len(el.points)
    return [(mx + (x - mx) * st.scale + st.dx, my + (y - my) * st.scale + st.dy) for x, y in el.points]


def _cut(pts, g):
    """折れ線を始点から全長の g（0〜1）だけ切り出す"""
    segs = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    left = sum(segs) * clamp(g)
    out = [pts[0]]
    for (a, b), L in zip(zip(pts, pts[1:]), segs):
        if left >= L:
            out.append(b); left -= L
            continue
        if left > 0 and L > 0:
            k = left / L
            out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
        break
    return out


def _line(d, el, st):
    if st.grow <= 0:
        return
    pts = _cut(line_points(el, st), st.grow)
    if len(pts) < 2:
        return
    w = max(1, round(el.width * st.scale))
    col = _rgba(el.color, st.opacity)
    if el.arrow:
        # 矢じり：長さ・幅とも線の太さの3倍。線は矢じりの根元で止めて、先端から線がはみ出さないようにする
        (ax, ay), (bx, by) = pts[-2], pts[-1]
        L = math.dist((ax, ay), (bx, by))
        if L > 0:
            ux, uy = (bx - ax) / L, (by - ay) / L
            head = 3 * w
            back = min(head, L)
            base = (bx - ux * back, by - uy * back)
            half = 1.5 * w * back / head
            d.polygon([(bx, by), (base[0] - uy * half, base[1] + ux * half),
                       (base[0] + uy * half, base[1] - ux * half)], fill=col)
            pts = pts[:-1] + [base]
    if len(pts) >= 2 and any(math.dist(a, b) > 0 for a, b in zip(pts, pts[1:])):
        d.line(pts, fill=col, width=w, joint="curve" if len(pts) > 2 else None)


def _ring(d, el, st):
    s = st.scale
    cx, cy = el.cx + st.dx, el.cy + st.dy
    r, w = max(1.0, el.r * s), max(1, round(el.width * s))
    box = [cx - r, cy - r, cx + r, cy + r]
    if el.track:
        d.arc(box, 0, 360, fill=_rgba(el.track, st.opacity), width=w)
    sweep = 360 * el.value * st.grow
    if sweep > 0:
        d.arc(box, -90, -90 + sweep, fill=_rgba(el.color, st.opacity), width=w)   # 12時から時計回り


DRAW = {"text": _text, "rect": _rect, "circle": _circle, "line": _line, "ring": _ring}


def render(d, t, sc, c, cr):
    if sc.num is not None:
        header(d, t, sc.num, sc.title)
    for el in sc.elements:                      # 配列の順に描く（後ろほど手前）
        st = state(el, t, c)
        if st is None or st.opacity <= 0:
            continue
        DRAW[el.kind](d, el, st)
    credit(d, cr)
