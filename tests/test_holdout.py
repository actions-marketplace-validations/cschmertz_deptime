"""The holdout's own tools (DT-QA-07, bench/holdout): the use reader, the labelling rules and the scorer's reading of
`diff_versions` events. Offline; nothing here installs or imports an indexed package."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from deptime.models import HistoryEvent

sys.path.insert(0, str(Path(__file__).parent.parent / "bench" / "holdout"))
import labels
import score
import uses


def _uses(tmp_path: Path, code: str, *roots: str) -> set[tuple]:
    (tmp_path / "m.py").write_text(code, encoding="utf-8")
    return {(u.kind, u.path, u.npos, u.kwargs, u.via) for u in uses.uses_in_tree(tmp_path, roots)}


def test_reader_names_calls_and_instance_members(tmp_path: Path) -> None:
    found = _uses(
        tmp_path,
        "import numpy as np\nimport httpx\nfrom google import genai\n"
        "x = np.array([1], dtype=float)\n"
        "c = httpx.Client(timeout=5)\nc.get('u', params={})\n"
        "genai.Client(api_key='k').models\n"
        "np.linalg.norm(x, *y)\n",
        "numpy",
        "httpx",
        "google.genai",
    )
    assert ("call", "numpy.array", 1, ("dtype",), "import") in found
    assert ("name", "numpy.linalg.norm", None, (), "import") in found
    assert not any(k == "call" and p == "numpy.linalg.norm" for k, p, *_ in found)  # a splat has no shape
    assert ("call", "httpx.Client.get", 1, ("params",), "instance") in found
    assert ("call", "google.genai.Client", 0, ("api_key",), "import") in found
    assert ("name", "google.genai.Client.models", None, (), "instance") in found


def test_reader_forgets_a_rebound_name(tmp_path: Path) -> None:
    found = _uses(tmp_path, "import httpx\nc = httpx.Client()\nc = object()\nc.get()\n", "httpx")
    assert not any(p == "httpx.Client.get" for _, p, *_ in found)


def test_reader_skips_virtualenvs(tmp_path: Path) -> None:
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "x.py").write_text("import httpx\nhttpx.get('u')\n", encoding="utf-8")
    assert uses.uses_in_tree(tmp_path, ("httpx",)) == []


CALL = {"kind": "call", "path": "p.f", "npos": 0, "kwargs": ["a"]}


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        ({"resolved": True, "binds": True}, (True, "")),
        ({"resolved": False, "error": "x"}, (False, "removed")),
        (
            {"resolved": None, "error": "ImportError: no torch"},
            (None, "probe can't tell: ImportError: no torch"),
        ),
        (
            {"resolved": True, "binds": False, "bind_error": "got an unexpected keyword argument 'a'"},
            (False, "param_removed"),
        ),
        (
            {"resolved": True, "binds": False, "bind_error": "missing a required argument: 'b'"},
            (False, "param_now_required"),
        ),
        (
            {"resolved": True, "binds": False, "bind_error": "too many positional arguments"},
            (False, "positional"),
        ),
        (
            {"resolved": True, "binds": None, "bind_error": "no signature found"},
            (None, "no signature: no signature found"),
        ),
    ],
)
def test_works_reads_the_probe(result: dict, expected: tuple) -> None:
    assert labels.works({"key": "k", **result}, CALL) == expected


def test_instance_member_needs_a_class_builder() -> None:
    use = {"kind": "name", "path": "p.make.x", "via": "instance"}
    assert labels.works({"resolved": True, "builder_is_class": False}, use)[0] is None
    assert labels.works({"resolved": True, "builder_is_class": True}, use) == (True, "")


def test_a_call_to_an_object_built_to_fail_breaks() -> None:
    """openai 1.x's `ChatCompletion` proxy resolves, and calling it raises (DT-QA-10): a call doesn't work, nor a name
    the project also calls; a name it only reads still works."""
    proxy = {"resolved": True, "raises_when_called": True, "binds": None, "bind_error": "unexpected object"}
    assert labels.works(proxy, CALL) == (False, "removed")
    name = {"kind": "name", "path": "p.f"}
    assert labels.works(proxy, name) == (True, "")
    assert labels.works(proxy, name, called=True) == (False, "removed")


def _ev(kind: str, version: str, path: str = "p.f", **detail) -> HistoryEvent:
    return HistoryEvent(path=path, version=version, kind=kind, detail=detail)


def test_state_at_to_follows_the_last_change_upgrading() -> None:
    removed_then_back = [_ev("removed", "1.2"), _ev("added", "1.5")]
    assert score._state_at_to(removed_then_back, "p.f", True, "added", "removed") is False
    assert score._state_at_to([_ev("removed", "1.2")], "p.f", True, "added", "removed") is True
    assert score._state_at_to([], "p.f", True, "added", "removed") is None


def test_state_at_to_follows_the_first_change_downgrading() -> None:
    # to=1.0, from=2.0: added in 1.3 means 1.0 lacks it.
    assert score._state_at_to([_ev("added", "1.3")], "p.f", False, "added", "removed") is True
    assert (
        score._state_at_to([_ev("removed", "1.3"), _ev("added", "1.6")], "p.f", False, "added", "removed")
        is False
    )


def test_state_at_to_reads_one_parameter() -> None:
    evs = [_ev("param_removed", "2.0", param="a"), _ev("param_added", "2.1", param="b")]
    assert score._state_at_to(evs, "p.f", True, "param_added", "param_removed", param="a") is True
    assert score._state_at_to(evs, "p.f", True, "param_added", "param_removed", param="b") is False
    assert score._state_at_to(evs, "p.f", True, "param_added", "param_removed", param="c") is None


def test_state_at_to_keyword_absorbed_by_var_keyword() -> None:
    """DT-QA-12: a parameter removed into `**kwargs` still takes the keyword upgrading, while the signature at `to`
    still has `**kwargs` (litellm 1.103's `completion`); not once that went too (pydantic-ai's `Agent(result_type=)`)."""
    evs = [_ev("param_removed", "1.103", param="model", absorbed_by_var_keyword=True)]
    args = (evs, "p.f", True, "param_added", "param_removed")
    assert score._state_at_to(*args, param="model", kwargs_at_to=True) is False
    assert score._state_at_to(*args, param="model", kwargs_at_to=False) is True
    plain = [_ev("param_removed", "1.103", param="model", absorbed_by_var_keyword=False)]
    assert score._state_at_to(
        plain, "p.f", True, "param_added", "param_removed", param="model", kwargs_at_to=True
    )


def test_required_at_to_upgrading_and_going_down() -> None:
    """Upgrading: the last change before `to` made it required (a default removed, or added without one). Going down:
    the first change after `to` made it optional (polars 0.19.6's `int_range(start, end)`, DT-QA-10)."""
    assert score._required_at_to([_ev("param_now_required", "2.0", param="a")], "p.f", "a", True)
    assert not score._required_at_to(
        [_ev("param_now_required", "2.0", param="a"), _ev("param_now_optional", "2.1", param="a")],
        "p.f",
        "a",
        True,
    )
    assert score._required_at_to([_ev("param_added", "2.0", param="a", required=True)], "p.f", "a", True)
    assert not score._required_at_to([_ev("param_added", "2.0", param="a", required=False)], "p.f", "a", True)
    assert score._required_at_to([_ev("param_now_optional", "1.3", param="end")], "p.f", "end", False)
    assert not score._required_at_to([_ev("param_now_required", "1.3", param="end")], "p.f", "end", False)
    # Added after `to`: not there at all, so not required (the keyword check covers a call that passes it).
    assert not score._required_at_to(
        [
            _ev("param_added", "1.2", param="end", required=True),
            _ev("param_now_optional", "1.3", param="end"),
        ],
        "p.f",
        "end",
        False,
    )


def test_by_position_places_positional_arguments() -> None:
    from deptime.models import ParamInfo

    def sig(*params: tuple[str, str]) -> list[ParamInfo]:
        return [ParamInfo(name=n, kind=k) for n, k in params]

    pk = "positional or keyword"
    graph = sig(("self", pk), ("state_schema", pk), ("config_schema", pk))
    assert score._by_position(graph, 1) == {"state_schema"}  # `StateGraph(State)` passes state_schema
    assert score._by_position(graph, 0) == set()
    assert score._by_position(None, 2) == set()
    star = sig(("a", "positional-only"), ("args", "variadic positional"), ("b", "keyword-only"))
    assert score._by_position(star, 3) == {"a"}


def test_positional_lost_counts_slots_after_an_event() -> None:
    """DT-CORE-50: pydantic 2.0 took `FieldInfo.__init__(default)` into `**kwargs`, which takes it only by keyword."""
    from deptime.models import ParamInfo

    def sig(*params: tuple[str, str]) -> list[ParamInfo]:
        return [ParamInfo(name=n, kind=k) for n, k in params]

    pk, kw = "positional or keyword", "variadic keyword"
    targets = ("p.F", "p.F.__init__")
    removed = [
        _ev("param_removed", "2.0", path="p.F.__init__", param="default", absorbed_by_var_keyword=True)
    ]
    v1, v2 = sig(("default", pk), ("kwargs", kw)), sig(("kwargs", kw))
    assert score._positional_lost(v1, v2, 1, 0, removed, targets) == "default"
    assert score._positional_lost(v1, v2, 1, 0, [], targets) is None  # no event says so
    assert score._positional_lost(v1, v2, 1, 1, removed, targets) is None  # the one may be an instance
    assert (
        score._positional_lost(v1, sig(("value", pk)), 1, 0, removed, targets) is None
    )  # renamed: a slot still
    assert score._positional_lost(v1, sig(("args", "variadic positional")), 1, 0, removed, targets) is None
    assert score._positional_lost(v1, None, 1, 0, removed, targets) is None
    keyword_only = [_ev("param_kind_changed", "2.0", path="p.F", param="default", to="keyword-only")]
    assert (
        score._positional_lost(v1, sig(("default", "keyword-only")), 1, 0, keyword_only, targets) == "default"
    )


def test_never_seen_at_to_reads_the_end_the_use_lands_on() -> None:
    """DT-CORE-54: langgraph 0.3.31 -> 0.0.37's `checkpoint.memory.InMemorySaver`, in no indexed release, is missing
    at 0.0.37 (and `unknown` at 0.3.31, from langgraph-checkpoint)."""
    from deptime.models import DiffResult, NeverSeenUse

    path = "lg.checkpoint.memory.InMemorySaver"
    res = DiffResult(
        package="lg",
        from_version="0.0.37",
        to_version="0.3.31",
        events=[],
        never_seen=[NeverSeenUse(path=path, missing_in=["0.0.37"])],
    )
    assert score._never_seen_at_to(res, path, up=False)  # going down to 0.0.37
    assert not score._never_seen_at_to(res, path, up=True)  # going up to 0.3.31: not missing there
    assert not score._never_seen_at_to(res, "lg.other", up=False)


def test_wilson_interval() -> None:
    lo, hi = score.wilson(0, 100)  # type: ignore[misc]
    assert lo == 0.0 and 0.03 < hi < 0.04
    assert score.wilson(0, 0) is None
    assert score.rate(1, 4).startswith("25.0% (1/4; ")


def test_abstentions_read_as_not_flagged() -> None:
    """DT-QA-29 reads an abstention as not flagged beside the holdout's own reading, as the model comparisons do."""
    c = {"tp": 8, "fp": 1, "fn": 1, "tn": 97, "abstain_breaks": 1, "abstain_works": 2}
    said = score.not_flagged(c)
    assert said.startswith("breaks found 80.0% (8/10; ")
    assert "working uses flagged 1.0% (1/100; " in said
    assert score.coverage_group({"package": "pypdf"}) == "the 7 added from 2026-11-23"
    assert score.coverage_group({"package": "numpy"}) == "the 53 covered before"


def test_probe_adds_setuptools_only_for_pkg_resources() -> None:
    """An environment is installed again with setuptools only when a check failed on importing pkg_resources and
    setuptools isn't there already (gradio 3.x, crewai 0.11; DT-QA-12)."""
    import probe

    missing = {
        "a": {"key": "a", "resolved": None, "error": "ModuleNotFoundError: No module named 'pkg_resources'"}
    }
    other = {"a": {"key": "a", "resolved": None, "error": "ModuleNotFoundError: No module named 'torch'"}}
    ok = {"a": {"key": "a", "resolved": True}}
    assert probe.needs_setuptools(missing, {"gradio": "3.23.0"})
    assert not probe.needs_setuptools(missing, {"gradio": "3.23.0", "setuptools": "67.7.2"})
    assert not probe.needs_setuptools(other, {"gradio": "3.23.0"})
    assert not probe.needs_setuptools(ok, {"gradio": "3.23.0"})


def test_probe_resolves_like_python_imports(tmp_path: Path) -> None:
    """Attributes first (a function named like its own module is what calls mean), then by import (a module a package
    registers in sys.modules under a name an attribute shadows). Runs the probe's checker on two local packages only."""
    import json
    import subprocess

    import probe

    (tmp_path / "aliaspkg").mkdir()
    (tmp_path / "aliaspkg" / "base.py").write_text("class ToolResult:\n    pass\n", encoding="utf-8")
    (tmp_path / "aliaspkg" / "__init__.py").write_text(
        "import sys\nfrom . import base\nsys.modules[__name__ + '.tool'] = base\n\n\ndef tool():\n    pass\n",
        encoding="utf-8",
    )
    (tmp_path / "dualpkg").mkdir()
    (tmp_path / "dualpkg" / "patch.py").write_text(
        "def patch(client, mode=None):\n    pass\n", encoding="utf-8"
    )
    (tmp_path / "dualpkg" / "__init__.py").write_text("from .patch import patch\n", encoding="utf-8")
    uses = [
        {"key": "alias", "kind": "name", "path": "aliaspkg.tool.ToolResult"},
        {"key": "dual", "kind": "call", "path": "dualpkg.patch", "npos": 0, "kwargs": ["mode"]},
        {"key": "gone", "kind": "name", "path": "dualpkg.nothing"},
    ]
    (tmp_path / "check.py").write_text(probe.CHECK, encoding="utf-8")
    (tmp_path / "uses.json").write_text(json.dumps(uses), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, "check.py", "uses.json"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    got = {r["key"]: r for r in map(json.loads, out.splitlines())}
    assert got["alias"]["resolved"] is True and got["alias"]["objkind"] == "class"
    assert got["dual"]["binds"] is False and "client" in got["dual"]["bind_error"]
    assert got["gone"]["resolved"] is False


def test_probe_sees_objects_built_to_fail(tmp_path: Path) -> None:
    """DT-QA-10: a proxy whose attributes are the proxy and whose __call__ only raises (openai 1.x's
    `APIRemovedInV1Proxy`), and a stub function that only raises; not an abstract method's NotImplementedError, nor a
    real function. Runs the probe's checker on a local package only."""
    import json
    import subprocess

    import probe

    (tmp_path / "gonepkg").mkdir()
    (tmp_path / "gonepkg" / "__init__.py").write_text(
        "class Removed(Exception):\n    pass\n\n\n"
        "class Proxy:\n"
        "    @property\n    def __class__(self):\n        return dict\n\n"
        "    def __getattr__(self, name):\n        return self\n\n"
        "    def __call__(self, *args, **kwargs):\n        raise Removed('gone in 1.0')\n\n\n"
        "ChatCompletion = Proxy()\n\n\n"
        "def old(x):\n    '''Removed.'''\n    raise Removed('use new')\n\n\n"
        "def new(x):\n    return x\n\n\n"
        "class Base:\n    def run(self):\n        raise NotImplementedError\n",
        encoding="utf-8",
    )
    uses = [
        {
            "key": "proxy",
            "kind": "call",
            "path": "gonepkg.ChatCompletion.create",
            "npos": 0,
            "kwargs": ["model"],
        },
        {"key": "proxyname", "kind": "name", "path": "gonepkg.ChatCompletion"},
        {"key": "stub", "kind": "call", "path": "gonepkg.old", "npos": 1, "kwargs": []},
        {"key": "real", "kind": "call", "path": "gonepkg.new", "npos": 1, "kwargs": []},
        {"key": "abstract", "kind": "name", "path": "gonepkg.Base.run"},
    ]
    (tmp_path / "check.py").write_text(probe.CHECK, encoding="utf-8")
    (tmp_path / "uses.json").write_text(json.dumps(uses), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, "check.py", "uses.json"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    got = {r["key"]: r for r in map(json.loads, out.splitlines())}
    assert got["proxy"]["resolved"] is True and got["proxy"].get("raises_when_called") is True
    assert got["proxyname"].get("raises_when_called") is True
    assert got["stub"].get("raises_when_called") is True and got["stub"]["binds"] is True
    assert "raises_when_called" not in got["real"]
    assert "raises_when_called" not in got["abstract"]


def test_probe_deprecation_is_about_the_name(tmp_path: Path) -> None:
    """DT-QA-08's truth: a warning that names the name, its own __deprecated__, a deprecation wrapper that isn't about
    a parameter, a docstring note about the object; not a parameter's note, a base's marker or another warning."""
    import json
    import subprocess

    import probe

    (tmp_path / "deppkg").mkdir()
    (tmp_path / "deppkg" / "__init__.py").write_text(
        '''import functools, warnings


def deprecated(f):
    @functools.wraps(f)
    def warning_emitting_wrapper(*a, **k):
        return f(*a, **k)
    return warning_emitting_wrapper


def deprecate_kwarg(name):
    def deco(f):
        @functools.wraps(f)
        def wrapper(*a, **k):
            return f(*a, **k)
        return wrapper
    return deco


@deprecated
def wrapped():
    pass


@deprecate_kwarg("x")
def kwarg_only(x=None):
    pass


def param_note(sep=None):
    """Read.

    Parameters
    ----------
    delim_whitespace : bool
        .. deprecated:: 2.2.0
    """


def top_note():
    """Summary.

    .. deprecated:: 1.0
    """


def calling_note(*clauses):
    """Join clauses.

    .. deprecated:: 1.4
       Calling it with no arguments is deprecated.
    """


from .deprecation import make_keyword_only


@make_keyword_only("x")
def keyword_wrapped(x=None):
    pass


class Old:
    __deprecated__ = "use New"


class Child(Old):
    pass


def warn_deprecated(since, message="", removal=""):
    warnings.warn(message, DeprecationWarning)


class Base:
    def __init__(self, *a, **k):
        pass


class WarnsInInit(Base):
    def __init__(self, *args, **kwargs):
        warnings.warn(
            "The class WarnsInInit is deprecated and will be removed in version 5."
            " Use Base instead.",
            FutureWarning,
        )
        super().__init__(*args, **kwargs)


class HelperInInit(Base):
    @deprecate_kwarg("unused")
    def __init__(self, runnable=None, **kwargs):
        """Initialize.

        Args: runnable
        """
        warn_deprecated(since="1.3.3", message=("HelperInInit is deprecated. " "Use Base instead."), removal="2.0")
        self.r = runnable


class InheritsInit(WarnsInInit):
    pass


class WarnsWhen(Base):
    def __init__(self, a=None):
        if a is not None:
            warnings.warn("WarnsWhen is deprecated", DeprecationWarning)


class WarnsAboutArg(Base):
    def __init__(self, a=None):
        warnings.warn("The `a` argument of WarnsAboutArg is deprecated", DeprecationWarning)


class WarnsOther(Base):
    def __init__(self):
        warnings.warn("Something else is deprecated", DeprecationWarning)


def __getattr__(name):
    if name == "legacy":
        warnings.warn("`legacy` is deprecated", DeprecationWarning, stacklevel=2)
        return 1
    if name == "noisy":
        warnings.warn("something else is deprecated", DeprecationWarning, stacklevel=2)
        return 2
    raise AttributeError(name)
''',
        encoding="utf-8",
    )
    (
        tmp_path / "deppkg" / "deprecation.py"
    ).write_text(  # matplotlib keeps make_keyword_only in deprecation.py
        "import functools\n\n\ndef make_keyword_only(name):\n    def deco(f):\n        @functools.wraps(f)\n"
        "        def wrapper(*a, **k):\n            return f(*a, **k)\n        return wrapper\n    return deco\n\n\n"
        "def helper():\n    pass\n",
        encoding="utf-8",
    )
    names = [
        "wrapped",
        "kwarg_only",
        "param_note",
        "top_note",
        "calling_note",
        "keyword_wrapped",
        "Old",
        "Child",
    ]
    names += ["WarnsInInit", "HelperInInit", "InheritsInit", "WarnsWhen", "WarnsAboutArg", "WarnsOther"]
    names += ["legacy", "noisy", "deprecation.helper"]
    uses = [{"key": n, "kind": "name", "path": f"deppkg.{n}"} for n in names]
    (tmp_path / "check.py").write_text(probe.CHECK, encoding="utf-8")
    (tmp_path / "uses.json").write_text(json.dumps(uses), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, "check.py", "uses.json"], cwd=tmp_path, capture_output=True, text=True, check=True
    ).stdout
    got = {r["key"]: r for r in map(json.loads, out.splitlines())}
    flagged = {k for k, r in got.items() if r["deprecation"]}
    want = {"top_note", "Old", "legacy", "WarnsInInit", "HelperInInit"}
    want |= {"wrapped"} if sys.version_info >= (3, 11) else set()
    assert flagged == want
    assert got["HelperInInit"]["deprecation"] == [
        "__init__ warns: warn_deprecated: 1.3.3 HelperInInit is deprecated. Use Base instead. 2.0"
    ]
    assert got["param_note"]["deprecation_other"] and got["noisy"]["deprecation_other"]


def test_regressions_on_shared_uses() -> None:
    base = {
        "uses": {
            "u|a": {"label": "breaks", "check_symbols": True, "diff_versions": True},
            "u|b": {"label": "works", "check_symbols": False, "diff_versions": None},
        },
        "tracebacks": {"t1": True},
    }
    same = {"uses": dict(base["uses"]), "tracebacks": {"t1": True, "t2": False}}  # a new case never fails it
    assert score.regressions(same, base) == []
    worse = {
        "uses": {
            "u|a": {"label": "breaks", "check_symbols": False, "diff_versions": True},
            "u|b": {"label": "works", "check_symbols": True, "diff_versions": None},
        },
        "tracebacks": {"t1": False},
    }
    failed = score.regressions(worse, base)
    assert any(f.startswith("check_symbols recall") for f in failed)
    assert any(f.startswith("check_symbols false-positive rate") for f in failed)
    assert any(f.startswith("explain_error") for f in failed)
    assert not any(f.startswith("diff_versions") for f in failed)


def test_exercise_rules_keep_their_uses() -> None:
    """The exercise stratum (DT-QA-10): each rule's use survives the cap, and the rules read the uses they name
    (2026-11f's, DT-QA-12: classes deprecated on their own __init__, huggingface_hub's `Repository` before 1.0.0 and
    langchain-core's `RunnableWithMessageHistory`)."""
    import collect

    hub = collect.EXERCISE["huggingface-hub"][2]
    assert collect.EXERCISE["huggingface-hub"][1] == "1.0.0"
    call = {"kind": "call", "path": "huggingface_hub.Repository", "npos": 0, "kwargs": ["local_dir"]}
    uses = [{"kind": "name", "path": f"huggingface_hub.f{i}"} for i in range(100)] + [call]
    kept, total = collect.capped(uses, "ex-x-huggingface-hub-up", hub)
    assert total == 101 and len(kept) == collect.MAX_USES and call in kept
    assert hub({"kind": "name", "path": "huggingface_hub.repository.Repository"})
    assert not hub({"kind": "name", "path": "huggingface_hub.Repository.git_pull"})
    assert not hub({**call, "via": "instance"})
    lc = collect.EXERCISE["langchain-core"][2]
    assert collect.EXERCISE["langchain-core"][1] is None
    assert lc({"kind": "name", "path": "langchain_core.runnables.history.RunnableWithMessageHistory"})
    assert lc({"kind": "call", "path": "langchain_core.runnables.RunnableWithMessageHistory", "npos": 2})
    assert not lc({"kind": "name", "path": "langchain_core.runnables.RunnableWithMessageHistory.invoke"})
    assert not lc({"kind": "name", "path": "langchain.schema.runnable.RunnableWithMessageHistory"})
