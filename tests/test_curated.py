"""The migration hints shipped in `deptime/curated.toml` (DT-DATA-08) and the checks each must pass (ADR 0006)."""

import html
import os
import re
from html.parser import HTMLParser

import httpx
import pytest

from deptime import stdlib
from deptime.config import load_coverage
from deptime.ingest.curated import curated_hints, hints_for


def test_every_curated_hint_is_well_formed():
    coverage = load_coverage()
    hints = curated_hints()
    assert hints, "curated.toml ships no hints"
    seen = set()
    for h in hints:
        func, _, rest = h.path.partition("(")
        if h.package == "python":  # the standard library's own removals (DT-DATA-48)
            module, _, name = func.rpartition(".")
            entry, named = stdlib.lookup(func), stdlib.lookup_name(module, name)
            assert (entry is not None and entry.module == func and entry.last is not None) or (
                named is not None and named.ranges[-1][1] is not None
            ), f"{func} isn't a removed standard module or name"
        else:
            spec = coverage.get(h.package)
            assert spec is not None, f"{h.package} is not covered"
            assert any(func == n or func.startswith(n + ".") for n in spec.import_names), h.path
        if rest:  # an argument: `path(param)`, and the target is the parameter to pass instead
            assert rest.endswith(")") and rest[:-1].isidentifier(), h.path
            assert h.target.isidentifier(), (h.path, h.target)
        else:
            assert all(part.isidentifier() for part in h.target.split(".")), (h.path, h.target)
        assert h.url.startswith("https://"), h.url
        assert 0 < len(h.quote) <= 300 and "\n" not in h.quote, h.path
        assert (h.package, h.path, h.target) not in seen, h.path
        seen.add((h.package, h.path, h.target))


def _last_name(path: str) -> str:
    """The name a quote has to mention: an argument, a class for its `__init__`, else the last part."""
    func, _, param = path.partition("(")
    if param:
        return param.removesuffix(")")
    parts = func.split(".")
    return parts[-2] if parts[-1] == "__init__" else parts[-1]


# Names a source spells differently from the code, and how the quote spells them.
SPELLED = {
    "completion_stream": "completions_stream",  # mistralai's MIGRATION.md, for `MistralClient.completion_stream`
    "FineTunes": "fine_tunes",  # openai's migration guide: `client.fine_tunes` is `openai.resources.FineTunes`
    "validation_time": "verification_time",  # cryptography 45.0's changelog, for the verifiers' `validation_time`
}


def test_every_curated_quote_names_the_old_name_and_its_replacement():
    # Case aside: selenium's guide says "a Service object" for the `service` argument.
    unnamed = []
    for h in curated_hints():
        quote = h.quote.lower()
        target = h.target if "(" in h.path else _last_name(h.target)
        for name in (_last_name(h.path), target):
            if SPELLED.get(name, name).lower() not in quote:
                unnamed.append(f"{h.path} -> {h.target}: the quote doesn't name {name}")
    assert not unnamed, "\n".join(unnamed)


def test_dspy_3_4_hints_name_what_its_release_table_says_replaces_the_experimental_lm_types():
    # DT-DATA-08 (#74): 3.4.0 removed the 3.3 experimental LM types, and its notes give a table of replacements.
    # Only names that table states belong here: a wrong replacement is worse than none (`dspy.Developer`,
    # `dspy.ToolCall` and `dspy.ToolResult` left with them, but the table doesn't say what replaces those).
    rows = {
        "`dspy.LMRequest`, `dspy.LMResponse` | `dspy.lm15.Request`, `dspy.lm15.Response`": {
            "dspy.LMRequest": "dspy.lm15.Request",
            "dspy.LMResponse": "dspy.lm15.Response",
        },
        "`dspy.LMMessage`, `dspy.LMConfig` | `dspy.lm15.Message`, `dspy.lm15.Config`": {
            "dspy.LMMessage": "dspy.lm15.Message",
            "dspy.LMConfig": "dspy.lm15.Config",
        },
        "`dspy.System(text)` | `Request(system=text, ...)`": {"dspy.System": "dspy.lm15.Request"},
        "`dspy.User(text)`, `dspy.Assistant(text)` | `Message.user(text)`, `Message.assistant(text)`": {
            "dspy.User": "dspy.lm15.Message.user",
            "dspy.Assistant": "dspy.lm15.Message.assistant",
        },
    }
    shipped = [h for h in hints_for("dspy") if h.url.endswith("/releases/tag/3.4.0")]
    assert {(h.quote, h.path): h.target for h in shipped} == {
        (quote, path): target for quote, hints in rows.items() for path, target in hints.items()
    }
    assert {h.url for h in shipped} == {"https://github.com/stanfordnlp/dspy/releases/tag/3.4.0"}


class _Text(HTMLParser):
    SKIP = frozenset({"script", "style", "noscript", "svg", "head"})
    BLOCK = frozenset(
        {"p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "br", "dt", "dd"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _get(client: httpx.Client, url: str, **kwargs) -> httpx.Response:
    for attempt in range(3):
        try:
            resp = client.get(url, **kwargs)
            resp.raise_for_status()
            return resp
        except httpx.HTTPError as exc:
            if attempt == 2:
                raise AssertionError(f"can't fetch {url}: {exc!r}") from exc
    raise AssertionError("unreachable")


def _page(client: httpx.Client, url: str) -> tuple[str, str | None]:
    """The text at `url` and, for a GitHub file with `#Lx-Ly`, those lines (3 lines of slack either side).

    A GitHub file is read raw, a release through the API (its body is markdown), an HTML page as its text.
    A Python file's adjacent string literals are joined, so a quote can be the message Python builds from them.
    """
    base, _, frag = url.partition("#")
    lines = None
    if m := re.match(r"https://github\.com/([^/]+/[^/]+)/blob/([^/]+)/(.+)", base):
        repo, ref, path = m.groups()
        resp = _get(client, f"https://raw.githubusercontent.com/{repo}/{ref}/{path}")
        text = resp.text
        if path.endswith(".ipynb"):
            text = "\n\n".join("".join(c["source"]) for c in resp.json()["cells"])
        if lm := re.fullmatch(r"L(\d+)(?:-L(\d+))?", frag):
            first, last = int(lm.group(1)), int(lm.group(2) or lm.group(1))
            lines = "\n".join(text.splitlines()[max(0, first - 4) : last + 3])
        if path.endswith(".py"):
            text, lines = (re.sub(r"(?<=[^\\])([\"'])\s*\n?\s*\1", "", t) if t else t for t in (text, lines))
        return text, lines
    if m := re.match(r"https://github\.com/([^/]+/[^/]+)/releases/tag/(.+)", base):
        token = os.environ.get("GITHUB_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        resp = _get(
            client, f"https://api.github.com/repos/{m.group(1)}/releases/tags/{m.group(2)}", headers=headers
        )
        return resp.json()["body"], None
    resp = _get(client, base)
    if "html" not in resp.headers.get("content-type", ""):
        return resp.text, None  # e.g. aistudio.google.com serves its docs to non-browsers as markdown
    parser = _Text()
    parser.feed(resp.text)
    return "".join(parser.parts), None


def _norm(s: str) -> str:
    """Compare text, not markup: entities, typographic quotes, markdown escapes, links, code and emphasis marks."""
    s = html.unescape(s).translate(
        str.maketrans(
            {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ", "\u00b6": " "}
        )
    )
    s = re.sub(r"\\([_*`\[\]()#.!-])", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    return " ".join(s.replace("`", "").replace("*", "").split())


def _quoted(quote: str, text: str) -> bool:
    """Each excerpt of the quote (" … " or " [...] " leaves text out) appears in `text`, in order. In a table row,
    " | " separates cells, which a rendered page shows without the bars."""
    excerpts = [x for x in re.split(r"\s*(?:…|\[\.\.\.\])\s*", quote) if x.strip()]
    page = _norm(text)
    for cells in (False, True):
        pos = 0
        for excerpt in excerpts:
            want = _norm(excerpt.replace(" | ", " ").strip(" |") if cells else excerpt)
            found = page.find(want, pos)
            if found < 0:
                break
            pos = found + len(want)
        else:
            return True
    return False


@pytest.mark.network
def test_every_curated_quote_appears_verbatim_at_its_url():
    pages: dict[str, tuple[str, str | None]] = {}
    wrong = []
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for h in curated_hints():
            if h.url not in pages:
                pages[h.url] = _page(client, h.url)
            text, lines = pages[h.url]
            if not _quoted(h.quote, text):
                wrong.append(f"{h.path}: not at {h.url}")
            elif lines is not None and not _quoted(h.quote, lines):
                wrong.append(
                    f"{h.path}: at {h.url.partition('#')[0]}, but not in lines {h.url.partition('#')[2]}"
                )
    assert not wrong, "\n".join(wrong)


def test_dspy_3_5_hints_name_what_its_upgrade_table_says_replaces_removed_apis():
    rows = {
        "Tool.format_as_litellm_function_call() | Tool.as_function_tool()": {
            "dspy.Tool.format_as_litellm_function_call": "dspy.Tool.as_function_tool",
        },
        "Image.from_PIL() | Image(pil_image)": {
            "dspy.Image.from_PIL": "dspy.Image",
        },
        "CodeAct, ProgramOfThought | Rebuild with RLM and re-optimize; old saved programs have no compatibility alias.": {
            "dspy.CodeAct": "dspy.RLM",
            "dspy.ProgramOfThought": "dspy.RLM",
        },
    }
    url = "https://dspy.ai/current/community/upgrading-to-3-5/"
    shipped = [h for h in hints_for("dspy") if h.url == url]
    assert {(h.quote, h.path): h.target for h in shipped} == {
        (quote, path): target for quote, hints in rows.items() for path, target in hints.items()
    }
    assert {h.url for h in shipped} == {url}


def test_pandas_2_0_hints_name_what_the_deprecating_release_says_replaces_the_leftover_removals():
    # DT-DATA-08 (#96): pandas 2.0 removed these (3.0 for date_parser), and each hint quotes the release that
    # deprecated the name, whose notes say what to use instead. `generic_parser` and `isAnchored` stay out on purpose.
    whatsnew = "https://pandas.pydata.org/docs/whatsnew/"
    expected = {
        "pandas.read_table(error_bad_lines)": ("on_bad_lines", "v1.3.0.html#other-deprecations"),
        "pandas.read_table(warn_bad_lines)": ("on_bad_lines", "v1.3.0.html#other-deprecations"),
        "pandas.read_table(date_parser)": ("date_format", "v2.0.0.html#deprecations"),
        "pandas.read_excel(date_parser)": ("date_format", "v2.0.0.html#deprecations"),
        "pandas.factorize(na_sentinel)": ("use_na_sentinel", "v1.5.0.html#other-deprecations"),
        "pandas.Index.factorize(na_sentinel)": ("use_na_sentinel", "v1.5.0.html#other-deprecations"),
        "pandas.np": ("numpy", "v1.0.0.html#deprecations"),
        "pandas.datetime": ("datetime.datetime", "v1.0.0.html#deprecations"),
        "pandas.offsets.BaseOffset.onOffset": (
            "pandas.offsets.BaseOffset.is_on_offset",
            "v1.0.0.html#deprecations",
        ),
        "pandas.arrays.DatetimeArray.week": (
            "pandas.arrays.DatetimeArray.isocalendar",
            "v1.1.0.html#deprecations",
        ),
        "pandas.io.date_converters.parse_date_time": ("pandas.to_datetime", "v1.2.0.html#deprecations"),
        "pandas.io.date_converters.parse_date_fields": ("pandas.to_datetime", "v1.2.0.html#deprecations"),
        "pandas.io.date_converters.parse_all_fields": ("pandas.to_datetime", "v1.2.0.html#deprecations"),
    }
    shipped = {h.path: (h.target, h.url) for h in hints_for("pandas") if h.path in expected}
    assert shipped == {path: (target, whatsnew + page) for path, (target, page) in expected.items()}
    paths = {h.path for h in hints_for("pandas")}
    assert not any(p.endswith((".generic_parser", ".isAnchored")) for p in paths)
