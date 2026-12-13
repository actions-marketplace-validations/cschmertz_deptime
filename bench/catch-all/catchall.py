"""Keywords that go into a catch-all (DT-QA-30), by the rules fixed in README.md here before the first scored run.

    uv run python bench/catch-all/catchall.py [--json <rows.json>] > results.md     the scored run, once
    uv run python bench/catch-all/catchall.py --dev                                 only what README.md says was seen

Part 1 reads the index in DEPTIME_HOME. Part 2 asks `check_symbols` about each labelled use of the eight holdout use
sets and the update pull requests at its `to` release, one use per query, through `../holdout/score.py`'s
`ask_check_symbols`, and records what `_accepts_kwarg` decided for each keyword of the use. `--dev` runs both parts on
what README.md says was seen first and nothing else: the two SQLAlchemy functions (Part 1) and the two cases from #89
(Part 2); it reads no labelled use. Nothing here changes DepTime's answers.

Where README.md leaves a choice, it is fixed here, before the scored run:

- A signature *names* a keyword when it has a parameter of that name that can be passed by keyword (not positional-
  only, not `*args`, not `**kwargs`), as `_accepts_kwarg` reads it.
- Part 1's callables are the spans with a signature and the class members with one (the `members` table, where every
  package's classes keep their own members, DT-DATA-16; `hidden` rows left out). A callable is its canonical path (else
  its path, or class.name), so a function exported under several paths counts once. History is walked per path (per
  class and name for a member); an event counts once per (package, callable, keyword, release that loses the warning).
  A callable's newest indexed release (item 1) is its last span with a signature.
- R1's ten packages are the ten with the most uses that have a caught keyword.
- A keyword that is neither named, caught nor rejected (a field of a class whose constructor is inherited, DT-CORE-70,
  or an argument the release deprecates without naming it, DT-DATA-37) is counted as *other*, not classed.
- R3's rate is over every working keyword-bearing call use (R1's count, answered or not). Its median and 90th
  percentile per upgrade are of how many uses would get a "can't tell", over the upgrades with at least one scored use.
- Decision (b)'s false-positive bar is on each set's `check_symbols` false-positive rate as the sets' results give it
  (flagged working uses over answered working uses, every kind of use), raised only by flags on uses `check_symbols`
  doesn't already flag. The rate with abstentions counted as not flagged is shown beside it.
- R4 reads the history of the callable whose signature `check_symbols` checked at `to` (a class's `__init__`), as
  `IndexStore.spans` gives it, and `to` as the indexed release `check_symbols` answered for.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from packaging.version import InvalidVersion, Version

HERE = Path(__file__).resolve().parent
HOLDOUT = HERE.parent / "holdout"
sys.path.insert(0, str(HOLDOUT))

from score import ask_check_symbols  # noqa: E402

from deptime import query  # noqa: E402
from deptime.config import Settings, load_coverage  # noqa: E402
from deptime.index.location import open_index  # noqa: E402
from deptime.query import DepTime  # noqa: E402

SETS = {
    **{s: HOLDOUT / s for s in ("2026-11", *(f"2026-11{c}" for c in "bcdefgh"))},
    "update pull requests": HERE.parent / "upgrade-check" / "prs",
}
# What README.md says was seen before this file was written, and all --dev reads.
SEEN = {
    ("sqlalchemy", "sqlalchemy.sql.schema.Table.__init__"),
    ("sqlalchemy", "sqlalchemy.engine.create.create_engine"),
}
ISSUE_89 = [
    {
        "id": "#89 dask: Table(..., autoload=True) at 2.0.7",
        "package": "sqlalchemy",
        "to": "2.0.7",
        "item": {
            "kind": "call",
            "path": "sqlalchemy.Table",
            "npos": 2,
            "kwargs": ["autoload"],
            "label": "breaks",
        },
    },
    {
        "id": "#89 jwql: create_engine(..., encoding=...) at 2.0.2",
        "package": "sqlalchemy",
        "to": "2.0.2",
        "item": {
            "kind": "call",
            "path": "sqlalchemy.create_engine",
            "npos": 1,
            "kwargs": ["encoding"],
            "label": "breaks",
        },
    },
]
# Part 1, item 3: `removed in [version] <v>`, <v> a version; "a future release" has no digits, so doesn't match.
STATED = re.compile(r"removed in (?:version )?v?(\d+(?:\.\d+)*)", re.IGNORECASE)
BY_KEYWORD = ("positional or keyword", "keyword-only")
CLASSES = ("named", "caught", "rejected", "no signature", "other")
R4_SHARE = 0.80  # decision (b): R4's new flags at least 80% breaks
R4_FPR_POINTS = 0.1  # and at most +0.1 points on any set's false-positive rate
R4_PACKAGES = 3  # decision (a): warning-gone events in at least 3 packages
R3_FIELD, R3_LIST = 0.20, 0.05


# ---------------------------------------------------------------------------------------------- signatures
def names_kw(params: list[dict], k: str) -> bool:
    return any(p["name"] == k and p["kind"] in BY_KEYWORD for p in params)


def has_varkw(params: list[dict]) -> bool:
    return any(p["kind"] == "variadic keyword" for p in params)


def _json(raw: str | None):
    return json.loads(raw) if raw else None


def stated(text: str | None) -> tuple[int, ...] | None:
    """The release a deprecation's text says the argument goes in, as a release tuple; None when it names none."""
    m = STATED.search(text or "")
    if not m:
        return None
    try:
        return Version(m.group(1)).release
    except InvalidVersion:
        return None


def _release(version: str, n: int) -> tuple[int, ...]:
    try:
        rel = Version(version).release
    except InvalidVersion:
        return ()
    return (rel + (0,) * n)[:n]


def in_series(version: str, v: tuple[int, ...]) -> bool:
    return _release(version, len(v)) == v


def at_or_after_series(version: str, v: tuple[int, ...]) -> bool:
    return _release(version, len(v)) >= v


def _varkw_raw(raw: str) -> bool:
    """Whether a signature's JSON takes `**kwargs`, parsing it only when the text could say so."""
    return "variadic keyword" in raw and has_varkw(json.loads(raw))


NEWEST, GONE = (
    "still deprecated at the newest indexed release",
    "no span of the callable at the next indexed release",
)


def _rank(outcome: dict | str) -> int:
    return 0 if isinstance(outcome, dict) else 2 if outcome == GONE else 1


def _next_span(
    spans: list[dict], i: int, k: str, text: str, key: str, versions: dict, pkg: str, last: int
) -> dict | str:
    """Item 4 for keyword `k`, deprecated through span i's `**kwargs`: the warning-gone event, or why it isn't one.
    `last` is the package's newest indexed release."""
    s = spans[i]
    nxt = spans[i + 1] if i + 1 < len(spans) and spans[i + 1]["first"] == s["last"] + 1 else None
    if nxt is None:
        return NEWEST if s["last"] == last else GONE
    nparams = _json(nxt["params"])
    if nparams is None or not has_varkw(nparams):
        return "next span takes no **kwargs (DT-CORE-64's case)"
    if names_kw(nparams, k):
        return "next span names the keyword"
    if k in (_json(nxt["deps"]) or {}):
        return "next span still deprecates it"
    v = stated(text)
    gone_in = versions[(pkg, nxt["first"])]
    return {
        "package": pkg,
        "callable": s["id"],
        "path": key,
        "keyword": k,
        "last_warned": versions[(pkg, s["last"])],
        "gone_in": gone_in,
        "text": text,
        "stated": ".".join(map(str, v)) if v else None,
        "in_series": bool(v) and in_series(gone_in, v),
    }


# ---------------------------------------------------------------------------------------------- Part 1
def _histories(store, only: set | None):
    """(package, history key, [span dicts in release order]) for every path in `spans` and every (class, name) in
    `members` that has a signature at some release."""
    conn = store.conn
    cur = conn.execute(
        "SELECT package, path, first_ordinal, last_ordinal, kind, canonical, params, deprecated_params"
        " FROM spans ORDER BY package, path, first_ordinal"
    )
    for (pkg, path), rows in groupby(cur, key=lambda r: (r[0], r[1])):
        spans = [
            {"first": r[2], "last": r[3], "kind": r[4], "id": r[5] or path, "params": r[6], "deps": r[7]}
            for r in rows
        ]
        if any(s["params"] for s in spans) and (only is None or any((pkg, s["id"]) in only for s in spans)):
            yield pkg, path, spans
    cur = conn.execute(
        "SELECT package, cls, name, first_ordinal, last_ordinal, kind, canonical, params, deprecated_params"
        " FROM members ORDER BY package, cls, name, first_ordinal"
    )
    for (pkg, cls, name), rows in groupby(cur, key=lambda r: (r[0], r[1], r[2])):
        spans = [
            {
                "first": r[3],
                "last": r[4],
                "kind": r[5],
                "id": r[6] or f"{cls}.{name}",
                "params": r[7],
                "deps": r[8],
            }
            for r in rows
            if r[5] != "hidden"
        ]
        if any(s["params"] for s in spans) and (only is None or any((pkg, s["id"]) in only for s in spans)):
            yield pkg, f"{cls}.{name}", spans


def part1(store, only: set | None) -> tuple[list[str], dict]:
    versions = {
        (r[0], r[1]): r[2] for r in store.conn.execute("SELECT package, ordinal, version FROM releases")
    }
    newest_ordinal: dict[str, int] = defaultdict(int)
    for pkg, o in versions:
        newest_ordinal[pkg] = max(newest_ordinal[pkg], o)
    newest: dict[tuple[str, str], tuple[int, bool]] = {}  # callable -> (last ordinal, takes **kwargs there)
    # (2): (package, callable, keyword) -> the deprecations' texts
    deprecated: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    # (package, callable, keyword, last release that warns) -> the event, or why it isn't one
    outcomes: dict[tuple, dict | str] = {}
    for pkg, key, spans in _histories(store, only):
        for i, s in enumerate(spans):
            if s["params"] is None or (only is not None and (pkg, s["id"]) not in only):
                continue
            cid, kw = (pkg, s["id"]), _varkw_raw(s["params"])
            if cid not in newest or newest[cid][0] < s["last"]:
                newest[cid] = (s["last"], kw)
            if not kw or not s["deps"]:
                continue
            params = json.loads(s["params"])
            for k, text in json.loads(s["deps"]).items():
                if names_kw(params, k):
                    continue
                deprecated[(pkg, s["id"], k)].append(text)
                okey = (pkg, s["id"], k, s["last"])
                got = _next_span(spans, i, k, text, key, versions, pkg, newest_ordinal[pkg])
                # One callable under several paths: an event on any path wins, then a path with a next span.
                if okey not in outcomes or _rank(got) < _rank(outcomes[okey]):
                    outcomes[okey] = got
    events = {k: o for k, o in outcomes.items() if isinstance(o, dict)}
    left_out = Counter(o for o in outcomes.values() if isinstance(o, str))
    by_pkg: dict[str, Counter] = defaultdict(Counter)
    for (pkg, _c), (_o, kw) in newest.items():
        by_pkg[pkg]["callables"] += 1
        by_pkg[pkg]["catch_alls"] += kw
    for (pkg, _c, _k), texts in deprecated.items():
        by_pkg[pkg]["deprecated"] += 1
        by_pkg[pkg]["stated"] += any(stated(t) for t in texts)
    for e in events.values():
        by_pkg[e["package"]]["events"] += 1
        by_pkg[e["package"]]["events_stated"] += bool(e["stated"])
        by_pkg[e["package"]]["events_in_series"] += e["in_series"]
    total = Counter()
    for c in by_pkg.values():
        total.update(c)
    with_events = sorted(p for p, c in by_pkg.items() if c["events"])

    out = ["## Part 1: the index", ""]
    out.append(
        f"- **1. Catch-alls:** {total['catch_alls']:,} of {total['callables']:,} callables with a signature take"
        f" `**kwargs` at their newest indexed release ({100 * total['catch_alls'] / max(total['callables'], 1):.1f}%)."
    )
    out.append(
        f"- **2. Keywords deprecated through a catch-all:** {total['deprecated']:,} (package, callable, keyword)."
    )
    out.append(f"- **3. Of those, whose text names a release:** {total['stated']:,}.")
    out.append(
        f"- **4. Warning gone:** {total['events']:,} events in {len(with_events)} package"
        f"{'' if len(with_events) == 1 else 's'}"
        + (f" ({', '.join(with_events)})" if with_events else "")
        + f". Their text names a release in {total['events_stated']}; of those, {total['events_in_series']} lose the"
        " warning in that release's series."
    )
    out.append(
        "- **Left out of 4** (deprecation spans, not events): "
        + ("; ".join(f"{why}: {n:,}" for why, n in left_out.most_common()) or "none")
        + "."
    )
    out += [
        "",
        "| package | callables | take `**kwargs` | deprecated through one | text names a release |"
        " warning gone | of those stated | in that series |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for pkg, c in sorted(by_pkg.items(), key=lambda x: (-x[1]["events"], -x[1]["catch_alls"], x[0])):
        out.append(
            f"| {pkg} | {c['callables']:,} | {c['catch_alls']:,} ({100 * c['catch_alls'] / max(c['callables'], 1):.0f}%)"
            f" | {c['deprecated']} | {c['stated']} | {c['events']} | {c['events_stated']} | {c['events_in_series']} |"
        )
    evs = sorted(events.values(), key=lambda e: (e["package"], e["callable"], e["keyword"]))
    out += ["", f"<details><summary>Warning-gone events ({len(evs)})</summary>", ""]
    out += [
        f"- `{e['package']}` `{e['callable']}({e['keyword']})`: warned to {e['last_warned']}, gone in {e['gone_in']}"
        + (f"; text names {e['stated']}" + (" (in series)" if e["in_series"] else "") if e["stated"] else "")
        + f': "{e["text"][:160]}"'
        for e in evs
    ]
    out += ["", "</details>"]
    summary = {
        "packages_with_events": with_events,
        "total": dict(total),
        "left_out": dict(left_out),
        "by_package": {p: dict(c) for p, c in by_pkg.items()},
    }
    return out, {"summary": summary, "events": evs}


# ---------------------------------------------------------------------------------------------- Part 2: recording
RECORD: list[dict] | None = None
_real_accepts = query._accepts_kwarg


def _recording_accepts(raw: str | None, kwarg: str) -> bool:
    """`_accepts_kwarg`, recording each decision `_check_symbols` asks of it, with the callable whose signature it read
    (the caller's `callable_span`) and the release. On Python 3.12 the comprehension that calls it runs in
    `_check_symbols`'s own frame (PEP 709)."""
    got = _real_accepts(raw, kwarg)
    if RECORD is not None:
        f = sys._getframe(1)
        if f.f_code.co_name == "_check_symbols":
            loc = f.f_locals
            span, row = loc.get("callable_span"), loc.get("row")
            RECORD.append(
                {
                    "package": loc.get("name"),
                    "path": span["path"] if span is not None else None,
                    "deps_at_to": _json(span["deprecated_params"]) or {} if span is not None else {},
                    "ordinal": row["ordinal"] if row is not None else None,
                    "version": row["version"] if row is not None else None,
                    "raw": raw,
                    "kwarg": kwarg,
                    "accepted": got,
                }
            )
    return got


query._accepts_kwarg = _recording_accepts


def ask(dt: DepTime, row: dict, item: dict) -> tuple[dict, object, list[dict]]:
    """score.py's answer for one use, DepTime's result for it, and what `_accepts_kwarg` decided while answering."""
    global RECORD
    got: dict = {}
    real = dt.check_symbols

    def capture(*a, **kw):
        got["res"] = real(*a, **kw)
        return got["res"]

    dt.check_symbols = capture  # type: ignore[method-assign]
    RECORD = []
    try:
        answer = ask_check_symbols(dt, row, [item])[0]
    finally:
        recorded, RECORD = RECORD, None
        del dt.check_symbols
    return answer, got["res"].results[0], recorded


def classify(answer: dict, result, recorded: list[dict], item: dict) -> dict:
    """Each keyword's class, or why the use is counted apart."""
    if not answer["answered"]:
        return {"apart": "not answered"}
    if result.status == "missing":
        return {"apart": "missing"}
    classes, seen = {}, {}
    for k in item.get("kwargs", []):
        recs = [r for r in recorded if r["kwarg"] == k]
        if k in result.rejected_kwargs:
            classes[k] = "rejected"
        elif not recs:
            classes[k] = "no signature"
        else:
            rec = recs[-1]
            params = _json(rec["raw"]) or []
            classes[k] = "named" if names_kw(params, k) else "caught" if has_varkw(params) else "other"
            seen[k] = rec
    return {"classes": classes, "records": seen}


def warning_gone(store, rec: dict, k: str) -> dict:
    """R4 and R4-stated for a caught keyword: an indexed release before `to` took it through the same callable's
    `**kwargs` with a deprecation naming it, and `to` no longer deprecates it; R4-stated, also the deprecation's text
    names a release and `to` is in that release's series or later."""
    if rec["path"] is None or k in rec["deps_at_to"]:
        return {"r4": False, "stated": False}
    r4 = r4_stated = False
    text = None
    for s in store.spans(rec["package"], rec["path"]):
        if s["first_ordinal"] >= rec["ordinal"]:
            continue
        params, deps = _json(s["params"]), _json(s["deprecated_params"]) or {}
        if params is None or not has_varkw(params) or names_kw(params, k) or k not in deps:
            continue
        r4, text = True, text or deps[k]
        if (v := stated(deps[k])) and at_or_after_series(rec["version"], v):
            r4_stated, text = True, deps[k]
    return {"r4": r4, "stated": r4_stated, "text": text}


# ---------------------------------------------------------------------------------------------- Part 2: scoring
def _load(root: Path) -> list[tuple[dict, list[dict]]]:
    upgrades = {
        r["id"]: r
        for r in (
            json.loads(x)
            for x in (root / "upgrades.jsonl").read_text(encoding="utf-8").splitlines()
            if x.strip()
        )
    }
    out = []
    for x in (root / "labels.jsonl").read_text(encoding="utf-8").splitlines():
        if not x.strip():
            continue
        lab = json.loads(x)
        items = [i for i in lab["items"] if i["label"] in ("works", "breaks")]
        if items:
            out.append((upgrades[lab["id"]], items))
    return out


def kw_call(i: dict) -> bool:
    return i["kind"] == "call" and bool(i.get("kwargs"))


def score_use(dt: DepTime, store, row: dict, item: dict) -> dict:
    answer, result, recorded = ask(dt, row, item)
    use = {
        "package": row["package"],
        "from": row.get("from"),
        "to": row["to"],
        "path": item["path"],
        "kind": item["kind"],
        "npos": item.get("npos"),
        "kwargs": item.get("kwargs", []),
        "label": item["label"],
        "change": item.get("change"),
        "detail": item.get("detail"),
        "answered": answer["answered"],
        "flagged": answer["answered"] and answer["flagged"],
        "said": answer.get("said") or answer.get("why"),
    }
    if not kw_call(item):
        return use
    c = classify(answer, result, recorded, item)
    use["apart"] = c.get("apart")
    use["classes"] = c.get("classes", {})
    use["caught"] = [k for k, v in use["classes"].items() if v == "caught"]
    gone = {k: warning_gone(store, c["records"][k], k) for k in use["caught"]}
    use["r4"] = sorted(k for k, g in gone.items() if g["r4"])
    use["r4_stated"] = sorted(k for k, g in gone.items() if g["stated"])
    use["r4_text"] = next((g["text"] for g in gone.values() if g.get("text")), None)
    use["callable"] = next((c["records"][k]["path"] for k in use["caught"]), None)
    return use


def _pct(x: int, n: int) -> str:
    return f"{100 * x / n:.1f}% ({x}/{n})" if n else "-"


def _nearest_rank(xs: list[int], q: float) -> int:
    s = sorted(xs)
    return s[max(0, math.ceil(q * len(s)) - 1)] if s else 0


def _usage(u: dict) -> str:
    args = ["_"] * (u.get("npos") or 0) + [f"{k}=" for k in u.get("kwargs", [])]
    return f"{u['path']}({', '.join(args)})" if u["kind"] == "call" else u["path"]


def part2(dt: DepTime, store, sets: dict[str, list[tuple[dict, list[dict]]]]) -> tuple[list[str], dict]:
    uses: list[dict] = []
    for name, rows in sets.items():
        for row, items in rows:
            for item in items:
                uses.append({"set": name, "upgrade": row["id"], **score_use(dt, store, row, item)})
    kw = [u for u in uses if kw_call(u)]
    classed = [u for u in kw if not u.get("apart")]
    apart = Counter(u["apart"] for u in kw if u.get("apart"))
    by_label = {lab: [u for u in kw if u["label"] == lab] for lab in ("works", "breaks")}
    caught = {lab: [u for u in rs if u.get("caught")] for lab, rs in by_label.items()}

    out = ["## Part 2: the labelled uses", ""]
    out.append(
        f"{len(uses):,} labelled uses in {len({(u['set'], u['upgrade']) for u in uses}):,} upgrades;"
        f" {len(kw):,} keyword-bearing call uses ({len(by_label['works']):,} work, {len(by_label['breaks']):,} break),"
        f" {len(classed):,} classed, counted apart: "
        + (", ".join(f"{why} {n}" for why, n in apart.most_common()) or "none")
        + "."
    )
    kclass = Counter(c for u in classed for c in u["classes"].values())
    out += ["", "Keywords of the classed uses: " + ", ".join(f"{c} {kclass[c]:,}" for c in CLASSES) + "."]

    # R1
    out += ["", "### R1: how common", ""]
    out += [
        "| | keyword-bearing call uses (work/break) | with a caught keyword (work/break) |",
        "|---|---|---|",
    ]

    def r1_row(label: str, rs: list[dict]) -> str:
        w = [u for u in rs if u["label"] == "works"]
        b = [u for u in rs if u["label"] == "breaks"]
        cw, cb = sum(bool(u.get("caught")) for u in w), sum(bool(u.get("caught")) for u in b)
        return (
            f"| {label} | {len(rs)} ({len(w)}/{len(b)}) | {cw + cb} ({_pct(cw, len(w))} of working,"
            f" {_pct(cb, len(b))} of breaks) |"
        )

    out.append(r1_row("**all**", kw))
    for name in sets:
        out.append(r1_row(name, [u for u in kw if u["set"] == name]))
    pkgs = Counter(u["package"] for u in kw if u.get("caught"))
    out += ["", "The ten packages with the most uses with a caught keyword:", ""]
    out += [
        "| package | keyword-bearing call uses (work/break) | with a caught keyword (work/break) |",
        "|---|---|---|",
    ]
    for pkg, _n in sorted(pkgs.items(), key=lambda x: (-x[1], x[0]))[:10]:
        out.append(r1_row(pkg, [u for u in kw if u["package"] == pkg]))
    kwords = Counter((u["package"], u["callable"], k) for u in kw for k in u.get("caught", []))
    out += ["", "<details><summary>Caught keywords, most used first</summary>", ""]
    out += [f"- `{p}` `{c}({k})`: {n}" for (p, c, k), n in kwords.most_common()]
    out += ["", "</details>"]

    # R2
    breaks = [u for u in uses if u["label"] == "breaks"]
    unflagged = [u for u in breaks if not u["flagged"]]
    unflagged_kw = [u for u in unflagged if kw_call(u)]
    hidden = [u for u in unflagged_kw if u.get("caught")]
    out += ["", "### R2: what it hides", ""]
    out.append(
        f"Of {len(breaks):,} breaks, `check_symbols` doesn't flag {len(unflagged):,} (abstentions counted as not"
        f" flagged); {len(unflagged_kw)} of those are keyword-bearing calls, and {len(hidden)} have a caught keyword."
    )
    out += [
        "",
        "Each, with the label's change and detail (whether they name the caught keyword is read by hand):",
        "",
    ]
    out += [
        f"- {u['set']}: `{u['package']}` {u['from']} → {u['to']}: `{_usage(u)}`, caught {u['caught']}"
        f" ({u.get('change')}: {(u.get('detail') or '')[:200]})"
        for u in hidden
    ]

    # R3
    works_kw = by_label["works"]
    r3_w, r3_b = len(caught["works"]), len(caught["breaks"])
    share = r3_w / len(works_kw) if works_kw else 0.0
    per_upgrade = Counter((u["set"], u["upgrade"]) for u in kw if u.get("caught"))
    counts = [per_upgrade.get(key, 0) for key in sorted({(u["set"], u["upgrade"]) for u in uses})]
    out += ["", '### R3: "can\'t tell"', ""]
    out.append(
        f'A "can\'t tell" for every caught keyword would reach {r3_w} working uses ({_pct(r3_w, len(works_kw))} of'
        f" working keyword-bearing call uses) and {r3_b} breaks ({_pct(r3_b, len(by_label['breaks']))} of"
        f" keyword-bearing breaks). Per upgrade ({len(counts)} with a scored use), uses that would get one: median"
        f" {statistics.median(counts) if counts else 0}, 90th percentile {_nearest_rank(counts, 0.9)}, most"
        f" {max(counts) if counts else 0}; {sum(c > 0 for c in counts)} upgrades would get at least one."
    )
    if share <= R3_LIST:
        r3_decision = "check_symbols gets the per-keyword field and check_upgrade lists them use by use"
    elif share <= R3_FIELD:
        r3_decision = "check_symbols gets the per-keyword field; check_upgrade gives one line with the count"
    else:
        r3_decision = (
            "nothing changes; the result goes to the maintainer (a narrower rule needs its own protocol)"
        )
    out += ["", f"**Decision (fixed in README.md):** {100 * share:.1f}% of working uses: {r3_decision}."]

    # R4
    out += ["", '### R4: "warning gone"', ""]
    decisions = {}
    for key, title in (("r4", "R4"), ("r4_stated", "R4-stated")):
        hit = [u for u in kw if u.get(key)]
        b_new = [u for u in hit if u["label"] == "breaks" and not u["flagged"]]
        b_old = [u for u in hit if u["label"] == "breaks" and u["flagged"]]
        w_new = [u for u in hit if u["label"] == "works" and not u["flagged"]]
        w_old = [u for u in hit if u["label"] == "works" and u["flagged"]]
        new = len(b_new) + len(w_new)
        out.append(
            f"- **{title}:** finds {len(b_new)} breaks `check_symbols` doesn't flag and {len(b_old)} it already flags;"
            f" flags {len(w_new) + len(w_old)} working uses ({len(w_new)} not already flagged). New flags: {new},"
            f" {_pct(len(b_new), new)} breaks."
        )
        worst = 0.0
        rows_fpr = []
        for name in sets:
            su = [u for u in uses if u["set"] == name]
            works = [u for u in su if u["label"] == "works"]
            answered = [u for u in works if u["answered"]]
            fp = sum(u["flagged"] for u in answered)
            added = sum(1 for u in w_new if u["set"] == name)
            before = 100 * fp / len(answered) if answered else 0.0
            after = 100 * (fp + added) / len(answered) if answered else 0.0
            worst = max(worst, after - before)
            rows_fpr.append(
                f"| {name} | {_pct(fp, len(answered))} | {_pct(fp + added, len(answered))} | +{after - before:.2f}"
                f" | {_pct(fp, len(works))} → {_pct(fp + added, len(works))} |"
            )
        out += [
            "",
            f"  | set ({title}) | false-positive rate | with its flags | points | abstentions as not flagged |",
            "  |---|---|---|---|---|",
            *(f"  {r}" for r in rows_fpr),
            "",
        ]
        ok_b = new == 0 or (len(b_new) / new >= R4_SHARE and worst <= R4_FPR_POINTS + 1e-9)
        decisions[key] = {"new": new, "breaks_new": len(b_new), "worst_points": worst, "meets_b": ok_b}
        lines = [f"`{u['package']}` {u['from']} → {u['to']}: `{_usage(u)}` ({u['label']})" for u in hit]
        out += [f"  <details><summary>Uses {title} flags ({len(hit)})</summary>", ""]
        out += [f"  - {x}" for x in lines] + ["", "  </details>", ""]
    return out, {"uses": uses, "r3_share": share, "r3_decision": r3_decision, "r4": decisions}


def issue_89(dt: DepTime, store) -> list[str]:
    out = [
        "## The two cases from #89",
        "",
        "| case | keyword | class | R3 | R4 | R4-stated | check_symbols said |",
        "|---|---|---|---|---|---|---|",
    ]
    notes: list[str] = []
    for case in ISSUE_89:
        row = {"id": case["id"], "package": case["package"], "from": None, "to": case["to"]}
        u = score_use(dt, store, row, case["item"])
        for k in u["kwargs"]:
            cls = u.get("classes", {}).get(k, u.get("apart"))
            out.append(
                f"| {case['id']} | `{k}` | {cls} | {'yes' if k in u.get('caught', []) else 'no'}"
                f" | {'yes' if k in u.get('r4', []) else 'no'} | {'yes' if k in u.get('r4_stated', []) else 'no'}"
                f" | {u['said']} |"
            )
        if u.get("r4_text"):
            notes.append(f'- {case["id"]}: the deprecation R4 reads, on `{u["callable"]}`: "{u["r4_text"]}"')
    return [*out, "", *notes]


def decide(p1: dict, p2: dict) -> list[str]:
    pkgs = p1["summary"]["packages_with_events"]
    a = len(pkgs) >= R4_PACKAGES
    r4, st = p2["r4"]["r4"], p2["r4"]["r4_stated"]
    if a and r4["meets_b"]:
        verdict = "R4 becomes a fix issue"
    elif a and st["meets_b"]:
        verdict = "R4-stated becomes a fix issue (R4 misses (b))"
    else:
        verdict = 'no fix issue for "warning gone"'
    return [
        "## Decisions (bars fixed in README.md)",
        "",
        f'- **"Warning gone":** (a) events in {len(pkgs)} packages (bar: {R4_PACKAGES}): {"met" if a else "missed"};'
        f" (b) R4: {r4['new']} new flags, {r4['breaks_new']} breaks, worst +{r4['worst_points']:.2f} points:"
        f" {'met' if r4['meets_b'] else 'missed'}; R4-stated: {st['new']} new flags, {st['breaks_new']} breaks, worst"
        f" +{st['worst_points']:.2f} points: {'met' if st['meets_b'] else 'missed'}. **{verdict}.**",
        f'- **"Can\'t tell":** {100 * p2["r3_share"]:.1f}% of working keyword-bearing call uses: **{p2["r3_decision"]}.**',
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--dev", action="store_true", help="only the two SQLAlchemy functions and #89's two cases"
    )
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    settings = Settings.from_env()
    store = open_index(settings.index_path)
    if store is None:
        print(f"no index at {settings.index_path}; run `deptime index pull` first", file=sys.stderr)
        return 2
    dt = DepTime(store, load_coverage(settings.coverage_file), settings.index_path)
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=HERE, check=False
    ).stdout.strip()
    out = [f"index built {store.built_at()}; DepTime at {commit or 'an unknown commit'}", ""]
    if a.dev:
        # Part 2's tallies on #89's two cases and two made-up working calls of the same functions: no labelled use.
        made_up = [
            {
                "kind": "call",
                "path": "sqlalchemy.create_engine",
                "npos": 1,
                "kwargs": ["echo"],
                "label": "works",
            },
            {
                "kind": "call",
                "path": "sqlalchemy.Table",
                "npos": 2,
                "kwargs": ["autoload_with"],
                "label": "works",
            },
        ]
        rows = [({"id": c["id"], "package": "sqlalchemy", "to": c["to"]}, [c["item"]]) for c in ISSUE_89]
        rows += [({"id": "made up", "package": "sqlalchemy", "from": "1.4.54", "to": "2.0.7"}, made_up)]
        p1_lines, p1 = part1(store, SEEN)
        p2_lines, p2 = part2(dt, store, {"dev": rows})
        dev = "(--dev: only the two SQLAlchemy functions from #89, and in Part 2 two made-up calls of them)"
        print(
            "\n".join(
                [*out, dev, "", *decide(p1, p2), "", *p1_lines, "", *p2_lines, "", *issue_89(dt, store)]
            )
        )
        return 0
    p1_lines, p1 = part1(store, None)
    p2_lines, p2 = part2(dt, store, {name: _load(root) for name, root in SETS.items()})
    out += [*decide(p1, p2), "", *p1_lines, "", *p2_lines, "", *issue_89(dt, store)]
    print("\n".join(out))
    if a.json:
        a.json.write_text(
            json.dumps({"part1": p1, "part2": p2}, indent=1, default=str) + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
