"""Draw the README's model chart from the scored replies (DT-QA-29): docs/assets/models-light.svg and models-dark.svg.

    uv run python tools/results_svg.py

Scores the 2026-11h upgrade holdout with bench/model-alone/upgrades/grade.py, as its results file does (a "can't
tell" counts as not flagged, how a check on a pull request behaves), and draws, for each model, the share of the
340 breaks it finds on its own and with DepTime's tools, beside the share of working uses it flags. No value in the
picture is typed by hand: a new run or a regraded reply redraws it.

The animation is CSS inside the SVG, like tools/demo_svg.py's: every element sits where the result puts it unless its
animation moves or hides it, so without animation, or with reduced motion, the finished chart shows.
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
PLOT = (204, 560)  # x of 0% and 100%
COLUMN = 604  # the working-code column
ROW_Y, ROW_STEP = 172, 48
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"

LOOP = 14.0  # seconds
MOVE = (
    6.0,
    20.0,
)  # percent of the loop: each filled dot slides from the model's own score to its score with tools
SHOW_VALUE = (20.0, 23.0)  # then its value appears
FADE_OUT = (95.0, 97.0)


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str
    border: str
    text: str
    muted: str
    grid: str
    link: str  # the line from a model's own score to its score with tools
    alone: str  # a model on its own: a ring
    tools: str  # with DepTime: a filled dot


# Colours checked with the dataviz skill's validator against each surface: the two marks pass the colour-blind and
# normal-vision separation floors; the ring's contrast warning is relieved by the value printed beside every mark.
LIGHT = Theme("light", "#F6F8FA", "#D1D9E0", "#1F2328", "#59636E", "#E1E6EB", "#B7C0C9", "#9AA3AD", "#2D6A9F")
DARK = Theme("dark", "#161B22", "#30363D", "#E6EDF3", "#9198A1", "#262C34", "#3D444D", "#5B636D", "#8DB4D8")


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


def ring(theme: Theme, x: float, y: float) -> str:
    return f'<circle cx="{x:.1f}" cy="{y}" r="6" fill="{theme.surface}" stroke="{theme.alone}" stroke-width="2.5"/>'


def dot(theme: Theme, x: float, y: float) -> str:
    return f'<circle cx="{x:.1f}" cy="{y}" r="7" fill="{theme.tools}" stroke="{theme.surface}" stroke-width="2"/>'


def draw(theme: Theme, results: dict[str, Score]) -> str:
    parts: list[str] = []
    rules: list[str] = []
    y_last = ROW_Y + ROW_STEP * (len(ROWS) - 1)
    total = results[DEPTIME]

    parts.append(_text(PAD, 44, "Finding the code an update breaks", "title"))
    parts.append(
        _text(
            PAD,
            67,
            f"Out of {total.breaks} breaks in real dependency updates: a new test set, first try",
            "sub",
        )
    )
    # The legend: a ring is a model on its own, a filled dot is DepTime's answer or a model using its tools.
    parts.append(ring(theme, PAD + 6, 95))
    parts.append(_text(PAD + 18, 100, "On its own", "sub"))
    parts.append(dot(theme, PAD + 114, 95))
    parts.append(_text(PAD + 126, 100, "With DepTime", "sub"))

    parts.append(_text(PLOT[0], 136, "Breaks found", "head"))
    parts.append(_text(COLUMN, 136, "Working code flagged", "head"))
    for tick in (0, 25, 50, 75, 100):
        x = x_at(tick)
        parts.append(
            f'<path d="M{x:.1f} {ROW_Y - 26}V{y_last + 18}" stroke="{theme.grid}" stroke-width="1"/>'
        )
        parts.append(_text(x, y_last + 38, f"{tick}%", "tick", "middle"))

    for n, (name, alone, tools) in enumerate(ROWS):
        y = ROW_Y + ROW_STEP * n
        parts.append(_text(PAD, y + 5, name, "row"))
        own = results[alone] if alone else None
        helped = results[tools] if tools else None
        if own and helped:
            x0, x1 = x_at(own.recall), x_at(helped.recall)
            length = x1 - x0
            parts.append(
                f'<path class="a l{n}" d="M{x0:.1f} {y}H{x1:.1f}" stroke="{theme.link}" stroke-width="2" '
                f'stroke-dasharray="{length:.1f}"/>'
            )
            parts.append(ring(theme, x0, y))
            parts.append(_text(x0, y - 13, pct(own.recall), "val", "middle"))
            parts.append(f'<g class="a m{n}">{dot(theme, x1, y)}</g>')
            parts.append(f'<g class="a v">{_text(x1, y - 13, pct(helped.recall), "val", "middle")}</g>')
            parts.append(_text(COLUMN, y + 5, f"{pct(own.flag_rate)} → {pct(helped.flag_rate)}", "num"))
            # The dot starts on the ring and slides to its place; the line draws behind it.
            rules.append(
                f"@keyframes m{n}{{0%,{MOVE[0]}%{{transform:translateX({-length:.1f}px);opacity:0}}"
                f"{MOVE[0] + 0.01}%{{opacity:1}}{MOVE[1]}%,{FADE_OUT[0]}%{{transform:translateX(0);opacity:1}}"
                f"{FADE_OUT[1]}%,100%{{transform:translateX(0);opacity:0}}}}.m{n}{{animation-name:m{n}}}"
                f"@keyframes l{n}{{0%,{MOVE[0]}%{{stroke-dashoffset:{length:.1f}px;opacity:1}}"
                f"{MOVE[1]}%,{FADE_OUT[0]}%{{stroke-dashoffset:0;opacity:1}}"
                f"{FADE_OUT[1]}%,100%{{stroke-dashoffset:0;opacity:0}}}}.l{n}{{animation-name:l{n}}}"
            )
        else:
            score = own or helped
            assert score is not None
            x = x_at(score.recall)
            parts.append(ring(theme, x, y) if own else dot(theme, x, y))
            parts.append(_text(x, y - 13, pct(score.recall), "val", "middle"))
            parts.append(_text(COLUMN, y + 5, pct(score.flag_rate), "num"))

    foot = y_last + 70
    parts.append(
        _text(PAD, foot, "A “can't tell” counts as not found.", "foot")
        + _text(PAD, foot + 18, f"Working code flagged: out of {total.works:,} uses that still work.", "foot")
    )
    height = foot + 34

    rules.append(
        f"@keyframes v{{0%,{SHOW_VALUE[0]}%{{opacity:0}}{SHOW_VALUE[1]}%,{FADE_OUT[0]}%{{opacity:1}}"
        f"{FADE_OUT[1]}%,100%{{opacity:0}}}}.v{{animation-name:v}}"
    )
    style = (
        f"text{{font-family:{SANS};fill:{theme.text}}}"
        ".title{font-size:17px;font-weight:600}"
        f".sub,.head,.tick,.foot{{fill:{theme.muted}}}.sub{{font-size:13px}}.head{{font-size:12px;font-weight:600}}"
        ".tick,.foot{font-size:12px}.row{font-size:14px}.val{font-size:12px;font-weight:600}"
        ".num{font-size:13px;font-variant-numeric:tabular-nums}"
        f".a{{animation-duration:{LOOP}s;animation-iteration-count:infinite;animation-timing-function:ease-in-out}}"
        + "".join(rules)
        + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    words = label(results)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
        f'role="img" aria-label="{escape(words)}"><title>{escape(words, quote=False)}</title>'
        f"<style>{style}</style>"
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
