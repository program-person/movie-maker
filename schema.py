"""台本JSONのスキーマ定義

対応する型：hook（つかみ）／list（箇条書き・注意点）／tier（位置づけ）／bars（棒グラフ）／
price（料金の比較）／cards（数字を大きく見せる事例）／end（締め）／canvas（部品を自由に並べる。DESIGN.md 5章）／
table（表）／linechart（折れ線グラフ）（docs/table-linechart-design.md）
型を増やすときは、Scene の Union に追加し、timed() で cue を持つ要素を返す。
"""
from decimal import Decimal
from typing import Annotated, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


def _blank(v) -> bool:
    """空白（改行・全角スペース含む）だけの文字列が入っていれば True（リストの中も見る）"""
    if isinstance(v, str):
        return v.strip() == ""
    if isinstance(v, list):
        return any(_blank(x) for x in v)
    return False


class Strict(BaseModel):
    # extra="forbid"：定義にないキー（打ち間違いなど）があったらエラーにする
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="after")
    @classmethod
    def no_blank(cls, v):
        # min_length=1 だけだと " " や "\n" が通るので、空白だけの文字列はここで弾く
        if _blank(v):
            raise ValueError("空白だけの文字列は使えません")
        return v


# ---------- 共通部品 ----------
class Line(Strict):
    """セリフ1つ。text は字幕、speak は読み上げ用（英語の固有名詞はカタカナにする）"""
    text: str = Field(min_length=1)
    speak: str = Field(min_length=1)


class Source(Strict):
    label: str = Field(min_length=1)
    url: HttpUrl


class Voice(Strict):
    # 今は使っていない（既存の台本が通るよう残している）。実際のエンジンは実行環境で決まる（voice.engine_name）
    engine: Literal["core"] = "core"
    style_id: int = 3                         # 3 = ずんだもんノーマル
    speed: float = Field(default=1.25, gt=0.5, le=2.0)


class Audio(Strict):
    """仕上げの音量目標。finish で loudnorm（2パス）をかけ、verify で確かめる"""
    lufs: float = Field(default=-14.0, ge=-24, le=-8)       # ラウドネスの目標（許容 ±1.0 LU）
    true_peak: float = Field(default=-1.0, ge=-6, le=0)     # トゥルーピークの上限（dBTP）


class Meta(Strict):
    title: str = Field(min_length=1)
    format: Literal["vertical"] = "vertical"  # 横型は必要になったら追加
    voice: Voice = Voice()
    audio: Audio = Audio()
    credit: str = Field(min_length=1)         # 画面下に出す出典表記（シーンごとに上書き可）
    sources: list[Source] = Field(min_length=1)  # 出典URLは必須


# 色は名前で指定する（実際の色は draw.PALETTE）
Color = Literal["fg", "sub", "acc", "warn", "gray", "blue", "card"]


class Timed(Strict):
    """表示タイミング：lines の cue 番目（0始まり）のセリフ開始から delay 秒後"""
    cue: int
    delay: float = Field(default=0.0, ge=0, le=5)


class Cued(Timed):
    text: str = Field(min_length=1)


class SceneBase(Strict):
    lines: list[Line] = Field(min_length=1)
    credit: Optional[str] = None              # None なら meta.credit を使う

    def timed(self) -> list[tuple[str, Timed]]:
        """cue を持つ要素の一覧（範囲チェック用）。型ごとに上書きする"""
        return []

    @model_validator(mode="after")
    def check_cues(self):
        for where, x in self.timed():
            if not 0 <= x.cue < len(self.lines):
                raise ValueError(f"{where} の cue={x.cue} が範囲外（lines は {len(self.lines)} 個）")
        return self


def _opt(name, x):
    return [(name, x)] if x else []


def _each(name, xs):
    return [(f"{name}[{i}]", x) for i, x in enumerate(xs)]


class Header(SceneBase):
    num: str = Field(pattern=r"^\d{2}$")          # 見出しの番号 "05" など
    title: str = Field(min_length=1)


# ---------- シーンの型 ----------
class HookScene(SceneBase):
    type: Literal["hook"]
    title: list[str] = Field(min_length=1, max_length=2)  # 大きいアクセント色の行
    lead: str = Field(min_length=1)                        # 白い中サイズの行
    big: str = Field(min_length=1)                         # 一番強い情報（ポップして出る）
    ask: Optional[Cued] = None                             # 「何が変わった？」など

    def timed(self): return _opt("ask", self.ask)


class ListItem(Timed):
    main: str = Field(min_length=1)   # "\n" で手動改行できる
    note: Optional[str] = None


class ListScene(Header):
    type: Literal["list"]
    style: Literal["normal", "warn"] = "normal"   # warn = 「!」マーク＋黄色
    items: list[ListItem] = Field(min_length=1, max_length=3)

    def timed(self): return _each("items", self.items)


class Tier(Timed):
    name: str = Field(min_length=1)
    desc: str = Field(min_length=1)
    color: Color
    highlight: bool = False            # True なら枠を横幅いっぱいにして目立たせる


class TierScene(Header):
    """位置づけ（上から順に並べ、間に ▲ を入れる）"""
    type: Literal["tier"]
    intro: Optional[Cued] = None       # 見出し下の小さい説明
    tiers: list[Tier] = Field(min_length=2, max_length=3)   # 上から順

    def timed(self): return _opt("intro", self.intro) + _each("tiers", self.tiers)


class Series(Strict):
    name: str = Field(min_length=1)
    color: Color                       # "acc" の系列だけ数値もアクセント色になる


class BarRow(Timed):
    label: str = Field(min_length=1)            # 左の見出し（日本語）
    sublabel: Optional[str] = None              # 右寄せの小さい文字（テスト名など）
    values: list[float] = Field(min_length=1)   # legend と同じ順・同じ個数


class BarsScene(Header):
    """棒グラフ（行ごとに系列の数だけ棒が伸びる）"""
    type: Literal["bars"]
    legend: list[Series] = Field(min_length=1, max_length=3)
    rows: list[BarRow] = Field(min_length=1, max_length=3)
    max: float = Field(default=100, gt=0)       # 棒の長さの基準（この値で最大幅）
    unit: str = Field(default="%", max_length=3)

    def timed(self): return _each("rows", self.rows)

    @model_validator(mode="after")
    def check_values(self):
        for i, r in enumerate(self.rows):
            if len(r.values) != len(self.legend):
                raise ValueError(f"rows[{i}].values は {len(self.legend)} 個必要（legend と同数）")
            if any(not 0 <= v <= self.max for v in r.values):
                raise ValueError(f"rows[{i}].values に 0〜{self.max:g} の範囲外の値")
        return self


class PriceRow(Timed):
    name: str = Field(min_length=1)
    old: str = Field(min_length=1)     # 表示用の文字列（"$5" など）
    new: str = Field(min_length=1)
    change: str = Field(min_length=1)  # 右端の変化率（"−20%" など）


class Summary(Timed):
    lines: list[str] = Field(min_length=1, max_length=2)   # 1行目が大きい


class PriceScene(Header):
    """料金の比較（旧 → 新）とまとめの帯"""
    type: Literal["price"]
    intro: Optional[Cued] = None
    rows: list[PriceRow] = Field(min_length=1, max_length=3)
    summary: Optional[Summary] = None
    note: Optional[Cued] = None        # 帯の下の小さい注記（※…）

    def timed(self):
        return (_opt("intro", self.intro) + _each("rows", self.rows)
                + _opt("summary", self.summary) + _opt("note", self.note))


class Card(Timed):
    big: str = Field(min_length=1)     # 大きい数字（"68万行" など）
    mid: str = Field(min_length=1)     # big の右に続く文
    rest: str = Field(min_length=1)    # 下の段


class CardsScene(Header):
    """数字を大きく見せる事例カード"""
    type: Literal["cards"]
    items: list[Card] = Field(min_length=1, max_length=2)   # 3枚目は字幕と重なる

    def timed(self): return _each("items", self.items)


class EndText(Cued):
    size: int = Field(ge=30, le=130)
    color: Color = "fg"
    y: int = Field(ge=200, le=1250)    # 文字の上端（中央揃え）。字幕枠は y≈1300 から


class EndScene(SceneBase):
    """締め（見出しなし、中央揃えの文字を自由に置く）"""
    type: Literal["end"]
    items: list[EndText] = Field(min_length=1, max_length=5)

    def timed(self): return _each("items", self.items)


# ---------- table・linechart（docs/table-linechart-design.md） ----------
def _check_cell(v):
    """表の文字：手動改行（\\n）は1つまで。空の行は作らせない"""
    if v is not None:
        parts = v.split("\n")
        if len(parts) > 2:
            raise ValueError("表の文字は2行まで（\\n は1つまで）")
        if any(p.strip() == "" for p in parts):
            raise ValueError("表の文字に空の行がある")
    return v


def _check_one_line(v):
    if v is not None and "\n" in v:
        raise ValueError("改行は使えません（1行で書く）")
    return v


Cell = Annotated[str, Field(min_length=1), AfterValidator(_check_cell)]
OneLine = Annotated[str, Field(min_length=1), AfterValidator(_check_one_line)]


class TableColumn(Strict):
    name: Cell
    highlight: bool = False            # True の列だけ文字をオレンジ・地をカードの色にする（1列まで）


class TableRow(Timed):
    label: Cell                                             # 左端の項目名
    cells: list[Optional[Cell]] = Field(min_length=1)       # columns と同じ個数。None（null）は値がない＝「—」


class TableScene(Header):
    """表（行ごとに出る）。長い文字は自動で折り返さず、入らなければ lint で止める"""
    type: Literal["table"]
    columns: list[TableColumn] = Field(min_length=1, max_length=3)   # 左端の項目の列は数えない
    rows: list[TableRow] = Field(min_length=2, max_length=6)
    note: Optional[Cued] = None

    def timed(self): return _each("rows", self.rows) + _opt("note", self.note)

    @model_validator(mode="after")
    def check_table(self):
        for i, r in enumerate(self.rows):
            if len(r.cells) != len(self.columns):
                raise ValueError(f"rows[{i}].cells は {len(self.columns)} 個必要（columns と同数）")
        if sum(c.highlight for c in self.columns) > 1:
            raise ValueError("highlight を true にできる列は1つまで")
        return self


def decimals_of(v: float) -> int:
    """小数の桁数（台本に書いたとおりの桁。66.4 → 1、82 → 0）"""
    return 0 if v == int(v) else -Decimal(repr(v)).as_tuple().exponent


LineColor = Literal["fg", "sub", "acc", "warn", "gray", "blue"]     # card は背景に近く、線が見えないので使わない


class LineSeries(Timed):
    """線1本。None（null）の所で線を切る"""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: OneLine
    color: LineColor
    values: list[Optional[Annotated[float, Field(strict=True, gt=-1e12, lt=1e12)]]]    # x と同じ個数

    @model_validator(mode="after")
    def check_values(self):
        vals = [v for v in self.values if v is not None]
        if len(vals) < 2:
            raise ValueError(f"{self.name}: 値が2つ以上必要（数字1つなら cards を使う）")
        if any(decimals_of(v) > 2 for v in vals):
            raise ValueError(f"{self.name}: 小数は2桁まで")
        return self


class LinechartScene(Header):
    """折れ線グラフ（線ごとに左から右へ伸びる）。横軸の間隔は必ず等しい"""
    type: Literal["linechart"]
    x: list[OneLine] = Field(min_length=2, max_length=12)
    series: list[LineSeries] = Field(min_length=1, max_length=3)
    unit: Optional[Annotated[OneLine, Field(max_length=3)]] = None
    zero: bool = True                  # False なら縦軸を途中から始める（注記が自動で出る）
    note: Optional[Annotated[Cued, AfterValidator(lambda n: (_check_one_line(n.text), n)[1])]] = None

    def timed(self): return _each("series", self.series) + _opt("note", self.note)

    @model_validator(mode="after")
    def check_chart(self):
        for i, s in enumerate(self.series):
            if len(s.values) != len(self.x):
                raise ValueError(f"series[{i}].values は {len(self.x)} 個必要（x と同数）")
        if len({s.color for s in self.series}) != len(self.series):
            raise ValueError("series の color が重複（線を色で見分けるため、同じ色は1回だけ）")
        return self


# ---------- canvas（DESIGN.md 5章） ----------
class CStrict(Strict):
    # canvas の数はすべて有限の値に限る（NaN・無限大を弾く。範囲のない count の値のため）
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


XPos = Annotated[int, Field(ge=0, le=1080)]
YPos = Annotated[int, Field(ge=0, le=1920)]
Ease = Literal["out", "in", "inout", "linear", "back"]
MOVE_EPS = 1e-9          # 0.1 + 0.2 のような小数の誤差で「重なり」と判定しないための余裕


class Pose(CStrict):
    """部品の状態（書いたキーだけ使う。書かなかった値は基準の状態か直前の状態）"""
    opacity: Optional[float] = Field(default=None, ge=0, le=1)
    dx: Optional[int] = Field(default=None, ge=-1500, le=1500)
    dy: Optional[int] = Field(default=None, ge=-1500, le=1500)
    scale: Optional[float] = Field(default=None, ge=0.2, le=3)

    def given(self) -> dict:
        return self.model_dump(exclude_none=True)


class Motion(Timed):
    """動き1つ：cue 番目のセリフ開始 + delay から dur 秒"""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dur: float = Field(default=0.5, ge=0, le=3)
    ease: Ease = "out"


class Enter(Motion):
    from_: Pose = Field(default_factory=Pose, alias="from")   # 出る前の状態（from は Python の予約語）
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


class Move(Motion):
    to: Pose                                   # その動きのあとの状態

    @model_validator(mode="after")
    def check_to(self):
        if not self.to.given():
            raise ValueError("moves の to に opacity / dx / dy / scale のどれかを書いてください")
        return self


class Exit(Motion):
    to: Pose = Field(default_factory=Pose)     # 書かなければ、直前の状態のまま終わりで消える


class ElementBase(CStrict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    enter: Enter
    moves: list[Move] = Field(default_factory=list, max_length=3)
    exit: Optional[Exit] = None

    def motions(self) -> list[tuple[str, Motion]]:
        """動きを起きる順に（enter → moves → exit）"""
        out = [("enter", self.enter)] + [(f"moves[{i}]", m) for i, m in enumerate(self.moves)]
        return out + ([("exit", self.exit)] if self.exit else [])

    @model_validator(mode="after")
    def check_order(self):
        # 同じ cue の中は「次の開始 ≥ 前の終わり」をここで調べる。cue が違う場合は声の長さで決まるので lint（ステップ3）
        ms = self.motions()
        for (pn, p), (nn, n) in zip(ms, ms[1:]):
            if n.cue < p.cue:
                raise ValueError(f"{self.id}: {nn} の cue={n.cue} が前の {pn} の cue={p.cue} より小さい")
            if n.cue == p.cue and n.delay + MOVE_EPS < p.delay + p.dur:
                raise ValueError(f"{self.id}: {nn} が前の {pn} の終わる前に始まる"
                                 f"（{pn} は delay {p.delay:g}+dur {p.dur:g}、{nn} は delay {n.delay:g}）")
        return self


class Count(CStrict):
    """数字が増える表示（enter の間に from → to）"""
    to: float
    from_: float = Field(default=0.0, alias="from")
    decimals: int = Field(default=0, ge=0, le=2)
    prefix: Optional[str] = Field(default=None, min_length=1, max_length=8)
    suffix: Optional[str] = Field(default=None, min_length=1, max_length=8)
    comma: bool = False
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


class TextEl(ElementBase):
    kind: Literal["text"]
    x: XPos
    y: YPos
    size: int = Field(ge=20, le=160)
    text: Optional[str] = Field(default=None, min_length=1)
    count: Optional[Count] = None
    color: Color = "fg"
    bold: bool = True
    anchor: Literal["lt", "mt", "rt", "lm", "mm", "rm"] = "lt"
    maxw: int = Field(default=870, ge=100, le=1080)
    bg: Optional[Color] = None                 # None なら画面の背景

    @model_validator(mode="after")
    def check_body(self):
        if (self.text is None) == (self.count is None):
            raise ValueError(f"{self.id}: text と count はどちらか1つだけ書いてください")
        return self


class Shape(ElementBase):
    fill: Optional[Color] = None
    outline: Optional[Color] = None
    width: int = Field(default=4, ge=1, le=20)  # 枠線の太さ（outline があるときだけ使う）
    alpha: float = Field(default=1.0, ge=0.1, le=1)

    @model_validator(mode="after")
    def check_paint(self):
        if self.fill is None and self.outline is None:
            raise ValueError(f"{self.id}: fill か outline の少なくとも1つが必要")
        return self


class RectEl(Shape):
    kind: Literal["rect"]
    x: XPos
    y: YPos
    w: int = Field(ge=1, le=1080)
    h: int = Field(ge=1, le=1920)
    radius: int = Field(default=0, ge=0, le=60)
    grow: Literal["none", "x", "y"] = "none"


class CircleEl(Shape):
    kind: Literal["circle"]
    cx: XPos
    cy: YPos
    r: int = Field(ge=4, le=540)


class LineEl(ElementBase):
    kind: Literal["line"]
    points: list[tuple[XPos, YPos]] = Field(min_length=2, max_length=20)
    color: Color
    width: int = Field(default=6, ge=2, le=30)
    arrow: bool = False


class RingEl(ElementBase):
    kind: Literal["ring"]
    cx: XPos
    cy: YPos
    r: int = Field(ge=20, le=540)
    width: int = Field(ge=2)                   # 上限は r（下で調べる）
    value: float = Field(ge=0, le=1)
    color: Color
    track: Optional[Color] = None

    @model_validator(mode="after")
    def check_width(self):
        if self.width > self.r:
            raise ValueError(f"{self.id}: width={self.width} が r={self.r} を超える")
        return self


Element = Annotated[Union[TextEl, RectEl, CircleEl, LineEl, RingEl], Field(discriminator="kind")]


class CanvasScene(SceneBase):
    """部品（文字・四角・円・線・リング）を座標と動きつきで並べる"""
    type: Literal["canvas"]
    num: Optional[str] = Field(default=None, pattern=r"^\d{2}$")
    title: Optional[str] = Field(default=None, min_length=1)
    elements: list[Element] = Field(min_length=1, max_length=40)

    def timed(self):
        return [(f"elements[{e.id}].{name}", m) for e in self.elements for name, m in e.motions()]

    @model_validator(mode="after")
    def check_canvas(self):
        if (self.num is None) != (self.title is None):
            raise ValueError("num と title は両方書くか、両方書かないか")
        seen = set()
        for e in self.elements:
            if e.id in seen:
                raise ValueError(f"部品の id「{e.id}」が重複")
            seen.add(e.id)
        return self


# type の値を見て、どのクラスで検証するかを決める（discriminated union）
Scene = Annotated[Union[HookScene, ListScene, TierScene, BarsScene, PriceScene, CardsScene, EndScene,
                        CanvasScene, TableScene, LinechartScene],
                  Field(discriminator="type")]


class Script(Strict):
    meta: Meta
    scenes: list[Scene] = Field(min_length=1)


def load(path: str) -> Script:
    with open(path, encoding="utf-8") as f:
        return Script.model_validate_json(f.read())


if __name__ == "__main__":
    import sys
    s = load(sys.argv[1])
    print(f"OK: {s.meta.title} / {len(s.scenes)} シーン / "
          f"セリフ {sum(len(sc.lines) for sc in s.scenes)} 個")
