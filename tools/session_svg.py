"""Draw the README's agent-session demo (DT-GTM-16) from a real Claude Code session: docs/assets/session-*.svg.

    uv run python tools/session_svg.py record     # run one real session and save it to docs/assets/session.json
    uv run python tools/session_svg.py            # redraw the pictures from the saved session

`record` builds the upgrade demo's project (`tools/demo_svg.py`: a small MCP server whose requirements.txt updates
httpx 0.27.2 -> 0.28.1 and mcp 1.26.0 -> 2.3.0, committed before the update), and runs `/deptime:fix-upgrade` in it
with `claude -p`, the repository's plugin and nothing of this session's environment, as DT-QA-27's arm B did: file
tools only inside the project, and no shell command but the plugin's own two. It saves what the session did (the
prompt, each message, tool call and result, with the project's path made relative; no thinking) and the diff it left.

Drawing reads only that file. What Claude and the tools wrote comes from the session, trimmed, never typed by hand;
the rest is how Claude Code shows a call ("Error:", "(No content)", an edit's line counts). A new session (a new
release, a changed command) means a new `record`; the window's title names the model that ran it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from demo_svg import (
    DARK,
    LIGHT,
    LINE,
    PAD_X,
    PROJECT,
    UPDATED,
    WIDTH,
    Span,
    Terminal,
    Theme,
    _git,
    _report_spans,
    _spans,
    _typed,
    _wrap,
)

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
SESSION = ASSETS / "session.json"
PLUGIN = ROOT / "integrations" / "claude-code"

PROMPT = "/deptime:fix-upgrade"
MODEL, EFFORT = "sonnet", "high"
LIMIT_S = 15 * 60
TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "WebSearch", "WebFetch", "Bash"]


def _pin() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from deptime import __version__

    return __version__


def _command() -> list[str]:
    pin = _pin()
    allowed = [
        *TOOLS[:-1],
        f"Bash(uvx deptime=={pin} check-upgrade:*)",
        "Bash(rm .deptime-report.md)",
        "mcp__plugin_deptime_deptime",
    ]
    return [
        "claude",
        "--print",
        "--model",
        MODEL,
        "--effort",
        EFFORT,
        "--restricted",
        "--plugin-dir",
        str(PLUGIN),
        "--tools",
        ",".join(TOOLS),
        "--allowedTools",
        " ".join(allowed),
        "--permission-mode",
        "dontAsk",
        "--no-session-persistence",
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def _child_env() -> dict[str, str]:
    """Nothing of the maintainer's session (`ANTHROPIC_*`, `CLAUDE*`), no claude.ai connectors, no auto memory."""
    keep = ("HOME", "PATH", "USER", "LOGNAME", "LANG", "TMPDIR", "SHELL")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(TERM="dumb", ENABLE_CLAUDEAI_MCP_SERVERS="false", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")
    return env


def _relative(value: object, roots: list[str]) -> object:
    """`value` with the project's absolute path made relative, as Claude Code shows it."""
    if isinstance(value, str):
        for root in roots:
            value = value.replace(root + "/", "").replace(root, ".")
        return value
    if isinstance(value, list):
        return [_relative(v, roots) for v in value]
    if isinstance(value, dict):
        return {k: _relative(v, roots) for k, v in value.items()}
    return value


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") == "text"
        )
    return ""


def steps(events: list[dict], roots: list[str]) -> list[dict]:
    """The session as Claude Code shows it: each message and each tool call with its result, in order."""
    out: list[dict] = []
    calls: dict[str, dict] = {}
    for ev in events:
        if ev.get("type") == "assistant":
            for block in ev.get("message", {}).get("content", []):
                if block.get("type") == "text" and block.get("text", "").strip():
                    out.append({"kind": "text", "text": _relative(block["text"].strip(), roots)})
                elif block.get("type") == "tool_use":
                    call = {
                        "kind": "tool",
                        "name": block["name"],
                        "input": _relative(block.get("input"), roots),
                    }
                    calls[block["id"]] = call
                    out.append(call)
        elif ev.get("type") == "user":
            content = ev.get("message", {}).get("content", [])
            for block in content if isinstance(content, list) else []:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_result"
                    and block["tool_use_id"] in calls
                ):
                    call = calls[block["tool_use_id"]]
                    call["result"] = _relative(_result_text(block.get("content")), roots)
                    call["is_error"] = bool(block.get("is_error"))
    return out


def record(raw: Path | None) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp, "weather")
        for files in (PROJECT, UPDATED):
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            if files is PROJECT:
                _git(str(root), "init", "-q")
                _git(str(root), "add", "-A")
                _git(str(root), "commit", "-qm", "base")
        run = subprocess.run(
            _command(),
            cwd=root,
            env=_child_env(),
            input=PROMPT,
            capture_output=True,
            text=True,
            timeout=LIMIT_S,
        )
        lines = run.stdout.splitlines()
        if raw:
            raw.write_text(run.stdout, encoding="utf-8")
        events = [json.loads(x) for x in lines if x.startswith("{")]
        _git(str(root), "add", "-A")
        diff = _git(str(root), "diff", "--cached", "--no-color", "--", ".", ":!requirements.txt")
        roots = sorted({str(root), str(root.resolve())}, key=len, reverse=True)
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in events if e.get("type") == "result"), {})
    if not result or result.get("is_error"):
        sys.exit(f"the session failed: {result.get('subtype') or run.stderr.strip()[:500]}")
    doc = {
        "recorded": date.today().isoformat(),
        "claude_code": init.get("claude_code_version"),
        "model": init.get("model"),
        "effort": EFFORT,
        "prompt": PROMPT,
        "steps": steps(events, roots),
        "diff": diff,
        "turns": result.get("num_turns"),
        "duration_ms": result.get("duration_ms"),
    }
    SESSION.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"wrote {SESSION.relative_to(ROOT)}: {len(doc['steps'])} steps, {doc['turns']} turns", file=sys.stderr
    )


# ----------------------------------------------------------------------------------------------------------- drawing
REPORT = ".deptime-report.md"
MCP_PREFIX = "mcp__plugin_deptime_"
CHAR = 8.4  # the width of one character at 14px
LOOP = 22.0  # seconds
TYPE_PROMPT = (0.4, 0.06)  # start (s), seconds per character
FIRST_STEP_AT = 2.4
RUNS = {"Bash": 0.9, "Read": 0.35, "Edit": 0.45}  # seconds before a call's result shows; MCP tools 0.5
AFTER_RESULT = 0.45
DIFF_STEP, TEXT_STEP = 0.07, 0.1
GAP = 8  # pixels between two blocks
LINE_FADE = 0.15


def shown(steps: list[dict]) -> list[dict]:
    """The steps the picture keeps: DepTime's checks, the report's first read, DepTime's tools, the edits, and the
    first sentence of the closing message. Side trips (`ls`, a refused shell write and the message about it, a
    second read of a file, deleting the report) are trimmed."""
    out: list[dict] = []
    read: set[str] = set()
    for step in steps:
        if step["kind"] == "text":
            continue
        name, inp = step["name"], step["input"]
        if name == "Bash" and not inp["command"].startswith("uvx deptime"):
            continue
        if name == "Read" and (inp["file_path"] != REPORT or REPORT in read):
            continue
        if name not in ("Bash", "Read", "Edit") and not name.startswith(MCP_PREFIX):
            continue
        read |= {inp["file_path"]} if name == "Read" else set()
        out.append(step)
    last = next(s for s in reversed(steps) if s["kind"] == "text")
    sentence = re.match(r"(.+?[.!?])(?:\s|$)", last["text"].splitlines()[0])
    out.append({"kind": "text", "text": sentence.group(1) if sentence else last["text"].splitlines()[0]})
    return out


def _short(path: str) -> str:
    """A name from its class on (`MCPServer.tool`), as the call's package and version already say where it is."""
    parts = path.split(".")
    first = next((i for i, p in enumerate(parts) if p[:1].isupper()), 0)
    return ".".join(parts[first:])


def _symbol(sym: dict) -> str:
    kwargs = sym.get("kwargs") or []
    return _short(sym["path"]) + (f"({', '.join(k + '=' for k in kwargs)})" if kwargs else "")


def header(step: dict) -> list[Span]:
    """The call's line, as Claude Code shows it: the tool in bold, then what it was given."""
    name, inp = step["name"], step["input"]
    if name == "Bash":
        return [("b", "Bash"), ("t", f"({inp['command']})")]
    if name == "Read":
        return [("b", "Read"), ("t", f"({inp['file_path']})")]
    if name == "Edit":
        return [("b", "Update"), ("t", f"({inp['file_path']})")]
    server, tool = name.removeprefix(MCP_PREFIX).split("__", 1)
    symbols = ", ".join(_symbol(s) for s in inp.get("symbols", []))
    args = f"{inp['package']} {inp['version']}: {symbols}" if symbols else json.dumps(inp)
    return [("b", f"{server} - {tool}"), ("t", f"({args})")]


def _numbered(result: str) -> list[str]:
    return [re.sub(r"^\s*\d+\t", "", line) for line in result.splitlines()]


def result_rows(step: dict) -> list[list[Span]]:
    """What the call returned: an error or "(No content)", the report's summary line, each name's status."""
    name, result = step["name"], step.get("result", "")
    if step.get("is_error"):
        return [[("x", f"Error: {result.splitlines()[0]}")]]
    if name == "Bash":
        return (
            [[("t", result)]]
            if result and "completed with no output" not in result
            else [[("m", "(No content)")]]
        )
    if name == "Read":
        lines = _numbered(result)
        summary = next((line for line in lines if line.startswith("**")), None)
        return [_report_spans(summary)] if summary else [[("t", f"Read {len(lines)} lines")]]
    if name.startswith(MCP_PREFIX):
        asked = {s["path"]: s for s in step["input"].get("symbols", [])}
        out = []
        for r in json.loads(result).get("results", []):
            rejected = r.get("rejected_kwargs") or []
            label = _symbol(asked.get(r["path"], {"path": r["path"]}))
            out.append(f"{label}: {r['status']}" + (f", rejects {', '.join(rejected)}" if rejected else ""))
        return [[("t", " · ".join(out))]]
    return [[("t", result.splitlines()[0])]]


def diff_rows(diff: str) -> tuple[str, list[tuple[str, int, str]]]:
    """The summary line Claude Code puts under an edit, and the hunk from the first changed line to the last, as
    (sign, line number, code)."""
    rows: list[tuple[str, int, str]] = []
    old = new = 0
    for line in diff.splitlines():
        if line.startswith("@@"):
            old, new = (int(n) for n in re.findall(r"[-+](\d+)", line)[:2])
        elif line.startswith(("---", "+++", "diff ", "index ")):
            continue
        elif line.startswith("-"):
            rows.append(("-", old, line[1:]))
            old += 1
        elif line.startswith("+"):
            rows.append(("+", new, line[1:]))
            new += 1
        elif line.startswith(" ") or line == "":
            rows.append((" ", new, line[1:]))
            old, new = old + 1, new + 1
    changed = [i for i, r in enumerate(rows) if r[0] != " "]
    rows = rows[changed[0] : changed[-1] + 1]
    added, removed = sum(r[0] == "+" for r in rows), sum(r[0] == "-" for r in rows)
    files = re.findall(r"^\+\+\+ b/(.+)$", diff, flags=re.M)
    summary = f"Updated {', '.join(files)} with {added} addition{'s' * (added != 1)} and {removed} removal{'s' * (removed != 1)}"
    return summary, rows


class Session(Terminal):
    """Claude Code's blocks: a dot beside each message and call, and a corner before each result."""

    def __init__(self, theme: Theme) -> None:
        super().__init__(LOOP, prompt="> ")
        self.styled = True
        self.theme = theme
        self.text: list[str] = []  # what the rows say, for the label

    def line(self, spans: list[Span], at: float, indent: str) -> float:
        """`spans` wrapped below `indent`, each row appearing in turn from `at`; the time after the last one."""
        for row in _wrap([("t", indent), *spans], indent + "  "):
            self.row(_spans(row), f"a {self.reveals.at(at, LINE_FADE)}")
            self.text.append("".join(t for _, t in row).strip())
            at += TEXT_STEP
        return at

    def dot(self, y: float, color: str, at: float) -> None:
        self.rows.append(
            f'<circle class="a {self.reveals.at(at)}" cx="{PAD_X + 4}" cy="{y - 5}" r="4" fill="{color}"/>'
        )

    def corner(self, y: float, at: float) -> None:
        x = PAD_X + 2 * CHAR + 3
        self.rows.append(
            f'<path class="a {self.reveals.at(at)}" d="M{x} {y - 14}V{y - 5}H{x + 1.6 * CHAR}" fill="none" '
            f'stroke="{self.theme.muted}" stroke-width="1.2"/>'
        )

    def diff(self, rows: list[tuple[str, int, str]], at: float) -> float:
        width = max(len(str(n)) for _, n, _ in rows)
        x = PAD_X + 5 * CHAR - 4
        for sign, number, code in rows:
            cls = self.reveals.at(at, LINE_FADE)
            if sign != " ":
                color = self.theme.added if sign == "+" else self.theme.error
                self.rows.append(
                    f'<rect class="a {cls}" x="{x}" y="{self.y - 14}" width="{WIDTH - PAD_X - x}" height="{LINE}" '
                    f'fill="{color}" fill-opacity="0.12"/>'
                )
            text = f"     {number:>{width}} {sign} {code}"
            self.row(_spans([("g" if sign == "+" else "x" if sign == "-" else "t", text)]), f"a {cls}")
            self.text.append(f"{sign} {code}".strip())
            at += DIFF_STEP
        return at


def model_name(model: str) -> str:
    """claude-sonnet-5-5 -> Claude Sonnet 5.5"""
    words = model.split("-")
    numbers = [w for w in words if w.isdigit()]
    return " ".join(w.capitalize() for w in words if not w.isdigit()) + (
        f" {'.'.join(numbers)}" if numbers else ""
    )


def draw(theme: Theme, session: dict) -> str:
    term = Session(theme)
    reveals = term.reveals
    typed, _ = _typed(session["prompt"], *TYPE_PROMPT, reveals)
    term.row(f'<tspan class="m">&gt; </tspan>{typed}')
    term.text.append(f"> {session['prompt']}")
    at = FIRST_STEP_AT
    for step in shown(session["steps"]):
        term.y += GAP
        if step["kind"] == "text":
            term.dot(term.y, theme.text, at)
            at = term.line(_report_spans(step["text"]), at, "  ")
            continue
        top = term.y
        term.dot(top, theme.muted, at)
        term.line(header(step), at, "  ")
        done = at + RUNS.get(step["name"], 0.5)
        term.dot(top, theme.error if step.get("is_error") else theme.added, done)
        if step["name"] == "Edit":
            summary, rows = diff_rows(session["diff"])
            term.corner(term.y, done)
            term.line([("t", summary)], done, "     ")
            at = term.diff(rows, done + DIFF_STEP)
        else:
            for n, spans in enumerate(result_rows(step)):
                if n == 0:
                    term.corner(term.y, done)
                at = term.line(spans, done, "     ")
        at += AFTER_RESULT
    if at > LOOP - 6:
        sys.exit(f"the session takes {at:.1f}s of a {LOOP}s loop: lengthen LOOP")
    term.y += GAP
    name = model_name(session["model"])
    label = f"A Claude Code session with {name}, trimmed. " + " ".join(t for t in term.text if t)
    return term.window(theme, at + 0.4, label, f"a real Claude Code session ({name}), trimmed")


def main(argv: list[str]) -> None:
    if argv[:1] == ["record"]:
        record(Path(argv[1]) if len(argv) > 1 else None)
        return
    session = json.loads(SESSION.read_text(encoding="utf-8"))
    for theme in (LIGHT, DARK):
        path = ASSETS / f"session-{theme.name}.svg"
        path.write_text(draw(theme, session), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1:])
