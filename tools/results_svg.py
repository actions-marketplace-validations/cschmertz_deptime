"""Draw the README's model chart from the scored replies (DT-QA-29): docs/assets/models-light.svg and models-dark.svg.

    uv run python tools/results_svg.py

Scores the 2026-11h upgrade holdout with bench/model-alone/upgrades/grade.py, as its results file does (a "can't
tell" counts as not flagged, how a check on a pull request behaves), and draws, for each model, the share of the
340 breaks it finds on its own (a grey bar) and with DepTime's tools (a blue bar), beside the share of working uses it
flags. No value in the picture is typed by hand: a new run or a regraded reply redraws it.

The animation is CSS inside the SVG, like tools/demo_svg.py's, and plays once: the bars grow and every figure counts up
from zero with its bar, then the chart stays. Every element sits where the result puts it unless its animation moves
it, so without animation, or with reduced motion, the finished chart shows. A picture can't tell when it scrolls into
view (an <img> runs its animation from page load, offscreen too), so the website starts it by loading the picture
only then (src/deptime/site.py); in the README it plays when the page loads.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
sys.path.insert(0, str(ROOT / "bench" / "model-alone" / "upgrades"))
import grade  # noqa: E402

SET = "2026-11h"
DEPTIME = "DepTime `check_symbols`, first run"
# Row label -> the grader's names for the model on its own and with DepTime's tools (None: not asked).
ROWS = (
    ("Qwen3.5 9B", "qwen/qwen3.5-9b alone (run 1)", "qwen/qwen3.5-9b with DepTime's tools (run 1)"),
    ("Claude Haiku 5.5", "claude-haiku-5-5 alone (run 1)", "claude-haiku-5-5 with DepTime's tools (run 1)"),
    ("Claude Sonnet 5.5", "claude-sonnet-5-5 alone (run 1)", None),
    ("DepTime, no AI model", None, DEPTIME),
)

WIDTH, PAD = 760, 24
PLOT = (196, 560)  # x of 0% and 100%
RIGHT = WIDTH - PAD - 8  # the false-alarm column's right edge
TOP = 152  # y of the first bar
BAR, PAIR_GAP, ROW_GAP = 16, 4, 22  # a bar's thickness, the gap inside a model's pair, the gap between models
RADIUS = 4  # the rounded data end; the baseline end stays square
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"

# The animation, once: the grey bars (each model on its own) grow together, then each blue bar (with DepTime) in turn,
# and each figure, its value and its false-alarm rate, counts up with its bar. Seconds.
START = 0.4  # the grey bars start growing
GREY = 1.2  # how long a grey bar takes
BLUE_START = 1.7  # the first blue bar starts
STAGGER = 0.35  # each next blue bar starts this much later
BLUE = 1.4  # how long a blue bar takes
EASE = (0.22, 0.8, 0.3, 1.0)  # the bars' ease-out, as a CSS cubic-bezier
FPS = 24  # figures shown per second while counting
STEP = 22  # px between a counting figure's frames: more than a line, so its window shows one


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str
    border: str
    text: str
    muted: str
    grid: str
    alone: str  # a model on its own: grey, recessive
    tools: str  # with DepTime, or DepTime itself: the accent


# One accent and a recessive grey (the emphasis form), checked with the dataviz skill's validator against each
# surface: the pair passes the colour-blind and normal-vision separation floors in both modes; the grey is grey on
# purpose, and its contrast warning in light mode is relieved by the value printed at the tip of every bar.
LIGHT = Theme("light", "#F6F8FA", "#D1D9E0", "#1F2328", "#59636E", "#E1E6EB", "#8C959F", "#2D6A9F")
DARK = Theme("dark", "#161B22", "#30363D", "#E6EDF3", "#9198A1", "#262C34", "#656D76", "#5C9AD6")


@dataclass(frozen=True)
class Score:
    found: int
    breaks: int
    flagged: int
    works: int

    @property
    def recall(self) -> float:
        return 100 * self.found / self.breaks

    @property
    def flag_rate(self) -> float:
        return 100 * self.flagged / self.works


def scores() -> dict[str, Score]:
    """Every answerer's score on the set, abstentions counted as not flagged."""
    grade.use_set(SET)
    rows = grade.load_rows(json.loads(grade.RELEASED.read_text(encoding="utf-8")))
    grade.load_answers(rows)
    out = {}
    for name in rows[0]["answers"]:
        c = grade.counts(rows, name, abstain_as_no=True)
        out[name] = Score(c["tp"], c["tp"] + c["fn"], c["fp"], c["fp"] + c["tn"])
    return out


def pct(value: float) -> str:
    """One decimal, or two below 1% so that small rates stay readable (0.03%, 0.16%)."""
    return f"{value:.2f}%" if value < 1 else f"{value:.1f}%"


def x_at(value: float) -> float:
    return PLOT[0] + (PLOT[1] - PLOT[0]) * value / 100


def _text(x: float, y: float, body: str, cls: str = "", anchor: str = "start") -> str:
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    c = f' class="{cls}"' if cls else ""
    return f'<text x="{x:.1f}" y="{y:.1f}"{a}{c}>{escape(body, quote=False)}</text>'


def bar(colour: str, x1: float, y: float, cls: str = "") -> str:
    """A bar from the baseline to x1: square where it starts, rounded at the data end."""
    x0, r, h = PLOT[0], RADIUS, BAR
    c = f' class="{cls}"' if cls else ""
    return (
        f'<path{c} d="M{x0} {y}H{x1 - r:.1f}A{r} {r} 0 0 1 {x1:.1f} {y + r}V{y + h - r}'
        f'A{r} {r} 0 0 1 {x1 - r:.1f} {y + h}H{x0}Z" fill="{colour}"/>'
    )


def ease(t: float) -> float:
    """How far along a bar is at time t (0 to 1) under the CSS cubic-bezier EASE."""
    x1, y1, x2, y2 = EASE

    def at(s: float, a: float, b: float) -> float:
        return 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s**2 * b + s**3

    lo, hi = 0.0, 1.0
    for _ in range(40):  # the curve's x rises with s, so halving finds the s for t
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if at(mid, x1, x2) < t else (lo, mid)
    return at((lo + hi) / 2, y1, y2)


def counting(final: float, seconds: float) -> list[str]:
    """A figure at each frame of its count, from zero to `final` in step with its bar, with the final's decimals."""
    last = max(1, round(seconds * FPS))
    digits = 2 if final < 1 else 1
    return [f"{final * ease(k / last):.{digits}f}%" for k in range(last)] + [pct(final)]


def strip(values: list[str]) -> str:
    """A counting figure's frames stacked upwards, the final one at y=0: sliding the strip down by STEP shows the
    one before."""
    last = len(values) - 1
    return "".join(f'<text y="{-(last - k) * STEP}">{v}</text>' for k, v in enumerate(values))


def swatch(colour: str, x: float, y: float) -> str:
    return f'<rect x="{x}" y="{y}" width="12" height="12" rx="3" fill="{colour}"/>'


def draw(theme: Theme, results: dict[str, Score]) -> str:
    parts: list[str] = []
    rules: list[str] = []
    total = results[DEPTIME]

    parts.append(_text(PAD, 44, "Finding the code an update breaks", "title"))
    parts.append(
        _text(PAD, 67, f"Out of {total.breaks} breaks in real dependency updates, on the first try", "sub")
    )
    parts.append(swatch(theme.alone, PAD, 87) + _text(PAD + 18, 98, "On its own", "sub"))
    parts.append(swatch(theme.tools, PAD + 110, 87) + _text(PAD + 128, 98, "With DepTime", "sub"))
    parts.append(_text(PLOT[0], 134, "Breaks found", "head"))
    parts.append(_text(RIGHT, 134, "False alarms", "head", "end"))

    # Each model's bars, top to bottom: on its own (grey), then with DepTime (blue); a row has one or both.
    y, marks = TOP, []
    for name, alone, tools in ROWS:
        shown = [(results[key], kind) for key, kind in ((alone, "alone"), (tools, "tools")) if key]
        height = BAR * len(shown) + PAIR_GAP * (len(shown) - 1)
        parts.append(_text(PAD, y + height / 2 + 5, name, "row"))
        for score, kind in shown:
            marks.append((score, kind, y))
            y += BAR + PAIR_GAP
        y += ROW_GAP - PAIR_GAP
    bottom = y - ROW_GAP

    for tick in (0, 25, 50, 75, 100):
        x = x_at(tick)
        parts.append(f'<path d="M{x:.1f} {TOP - 10}V{bottom + 10}" stroke="{theme.grid}" stroke-width="1"/>')
        parts.append(_text(x, bottom + 30, f"{tick}%", "tick", "middle"))

    clips: list[str] = []
    blue = 0
    for n, (score, kind, top) in enumerate(marks):
        x1, base = x_at(score.recall), top + 12
        length = x1 - PLOT[0]
        if kind == "alone":
            delay, seconds, colour = START, GREY, theme.alone
        else:
            delay, seconds, colour = BLUE_START + STAGGER * blue, BLUE, theme.tools
            blue += 1
        # The bar slides out from behind the baseline (the plot's clip hides it until then); its value rides on its
        # tip and counts up, each figure behind a window one frame tall, and so does its false-alarm rate.
        found, flagged = counting(score.recall, seconds), counting(score.flag_rate, seconds)
        assert len(found) == len(flagged)
        parts.append(f'<g clip-path="url(#plot)">{bar(colour, x1, top, f"s{n}")}</g>')
        parts.append(
            f'<g class="s{n}"><g clip-path="url(#v{n})"><g class="val" transform="translate({x1 + 8:.1f} {base})">'
            f'<g class="c{n}">{strip(found)}</g></g></g></g>'
        )
        parts.append(
            f'<g clip-path="url(#f{n})"><g class="num" text-anchor="end" transform="translate({RIGHT} {base})">'
            f'<g class="c{n}">{strip(flagged)}</g></g></g>'
        )
        clips.append(
            f'<clipPath id="v{n}"><rect x="{x1 + 4:.1f}" y="{top - 4}" width="64" height="{STEP}"/></clipPath>'
            f'<clipPath id="f{n}"><rect x="{RIGHT - 76}" y="{top - 4}" width="80" height="{STEP}"/></clipPath>'
        )
        rules.append(
            f".s{n}{{animation:s{n} {seconds}s cubic-bezier({','.join(map(str, EASE))}) {delay:.2f}s both}}"
            f"@keyframes s{n}{{from{{transform:translateX({-length:.1f}px)}}to{{transform:none}}}}"
            f".c{n}{{animation:c{n} {seconds}s steps({len(found)},jump-none) {delay:.2f}s both}}"
            f"@keyframes c{n}{{from{{transform:translateY({(len(found) - 1) * STEP}px)}}to{{transform:none}}}}"
        )

    foot = bottom + 58
    parts.append(
        _text(PAD, foot, "A “can't tell” counts as not found.", "foot")
        + _text(
            PAD,
            foot + 18,
            f"False alarms: working code flagged as broken, out of {total.works:,} uses that still work.",
            "foot",
        )
    )
    height = foot + 34

    style = (
        f"text{{font-family:{SANS};fill:{theme.text}}}"
        ".title{font-size:17px;font-weight:600}"
        f".sub,.head,.tick,.foot{{fill:{theme.muted}}}.sub{{font-size:13px}}.head{{font-size:12px;font-weight:600}}"
        ".tick,.foot{font-size:12px}.row{font-size:14px}.val{font-size:12px;font-weight:600}"
        ".num{font-size:13px;font-variant-numeric:tabular-nums}"
        + "".join(rules)
        + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    words = label(results)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
        f'role="img" aria-label="{escape(words)}"><title>{escape(words, quote=False)}</title>'
        f"<style>{style}</style>"
        f'<defs><clipPath id="plot"><rect x="{PLOT[0]}" y="0" width="{WIDTH - PLOT[0]}" height="{height}"/></clipPath>'
        f"{''.join(clips)}</defs>"
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="10" fill="{theme.surface}" '
        f'stroke="{theme.border}"/>'
        f"{''.join(parts)}</svg>\n"
    )


def label(results: dict[str, Score]) -> str:
    """The chart in words, for screen readers and anywhere the picture doesn't load."""
    said = []
    for name, alone, tools in ROWS:
        own = results[alone] if alone else None
        helped = results[tools] if tools else None
        if own and helped:
            said.append(
                f"{name} finds {pct(own.recall)} on its own and {pct(helped.recall)} with DepTime, flagging "
                f"{pct(own.flag_rate)} and {pct(helped.flag_rate)} of working code."
            )
        else:
            score = own or helped
            assert score is not None
            said.append(f"{name} finds {pct(score.recall)} and flags {pct(score.flag_rate)} of working code.")
    total = results[DEPTIME]
    return (
        f"Chart: finding the code an update breaks, out of {total.breaks} breaks in real updates. "
        + " ".join(said)
    )


def main() -> None:
    results = scores()
    for theme in (LIGHT, DARK):
        path = ASSETS / f"models-{theme.name}.svg"
        path.write_text(draw(theme, results), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
