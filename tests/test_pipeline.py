"""Offline end-to-end: real wheel zips served through httpx.MockTransport -> pipeline -> index -> explain_error."""

import ast
import hashlib
import io
import sys
import tarfile
import weakref
import zipfile
from datetime import UTC, date, datetime
from importlib import resources

import httpx
import pytest

from deptime import cli
from deptime.config import Coverage, DroppedKwargsRule, PackageSpec, ServedRule, VersionPolicy
from deptime.index.store import IndexStore
from deptime.ingest import pipeline, pypi
from deptime.ingest.pipeline import IngestReport, coverage_summary, ingest_package, snapshot_path
from deptime.ingest.snapshot import ApiSnapshot, LazySnapshot, SymbolRecord
from deptime.models import SymbolQuery
from deptime.query import DepTime
from tests.conftest import HTTPX, RELEASED_AT, SNAPSHOTS

SPEC = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B")
CLASSIC = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", own_members=False)
POLICY = VersionPolicy(date(2023, 1, 1), 12, False, False)
V1_INIT = (
    "import warnings\n\n"
    "class Client:\n"
    "    def __init__(self, *, proxy=None, proxies=None):\n"
    "        if proxies:\n"
    "            warnings.warn(\"The 'proxies' argument is deprecated. Use 'proxy' instead.\", DeprecationWarning)\n"
)
V2_INIT = "class Client:\n    def __init__(self, *, proxy=None):\n        pass\n"


def _wheel(init_source: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("fakepkg/__init__.py", 'from fakepkg._client import Client\n__all__ = ["Client"]\n')
        zf.writestr("fakepkg/_client.py", init_source)
    return buf.getvalue()


WHEELS = {
    "fakepkg-1.0.0-py3-none-any.whl": _wheel(V1_INIT),
    "fakepkg-2.0.0-py3-none-any.whl": _wheel(V2_INIT),
}


def _project_page(project: str, wheels: dict[str, bytes]) -> dict:
    files = []
    for i, (name, data) in enumerate(wheels.items()):
        files.append(
            {
                "filename": name,
                "url": f"https://files.example/{name}",
                "hashes": {"sha256": hashlib.sha256(data).hexdigest()},
                "upload-time": f"2026-0{i + 1}-01T00:00:00Z",
                "yanked": False,
            }
        )
    return {"name": project, "files": files, "meta": {"api-version": "1.4"}}


def _simple_index() -> dict:
    return _project_page("fakepkg", WHEELS)


def _client(serve_files: bool = True, only: tuple[str, ...] = ()) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://pypi.org/simple/fakepkg/":
            return httpx.Response(200, json=_simple_index())
        name = url.rsplit("/", 1)[-1]
        if serve_files and name in WHEELS and (not only or name in only):
            return httpx.Response(200, content=WHEELS[name])
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_pipeline_end_to_end(tmp_path):
    store = IndexStore.memory()
    with _client() as client:
        report = ingest_package(
            SPEC, POLICY, store, tmp_path, client=client, today=date(2026, 10, 17), log=lambda _m: None
        )
    assert report.failed == {} and report.built == ["1.0.0", "2.0.0"]
    assert report.stats.releases == 2

    dt = DepTime(store, Coverage(POLICY, (SPEC,)))
    res = dt.explain_error(
        "TypeError: Client.__init__() got an unexpected keyword argument 'proxies'", {"fakepkg": "2.0.0"}
    )
    top = res.findings[0]
    assert (top.symbol, top.issue, top.last_version_with, top.deprecated_in) == (
        "fakepkg.Client.__init__(proxies)",
        "param_removed",
        "1.0.0",
        "<=1.0.0",
    )
    assert [r.target for r in top.replacements] == ["proxy"]

    # Second run hits the snapshot cache: nothing is rebuilt from artifacts.
    with _client(serve_files=False) as client:
        again = ingest_package(
            SPEC, POLICY, store, tmp_path, client=client, today=date(2026, 10, 17), log=lambda _m: None
        )
    assert again.cached == ["1.0.0", "2.0.0"] and again.failed == {}


def test_total_failure_keeps_existing_index(tmp_path):
    store = IndexStore.memory()
    with _client() as client:
        ingest_package(
            SPEC, POLICY, store, tmp_path / "a", client=client, today=date(2026, 10, 17), log=lambda _m: None
        )
    with _client(serve_files=False) as client:  # fresh cache dir + artifacts unavailable
        report = ingest_package(
            SPEC, POLICY, store, tmp_path / "b", client=client, today=date(2026, 10, 17), log=lambda _m: None
        )
    assert set(report.failed) == {"1.0.0", "2.0.0"} and report.stats is None
    assert [r["version"] for r in store.releases("fakepkg")] == ["1.0.0", "2.0.0"]


def test_pypi_outage_rebuilds_from_cached_snapshots(tmp_path, no_retry_wait):
    """CI builds a fresh index each night; an outage must not drop a package from what gets published."""
    with _client() as client:
        ingest_package(
            SPEC,
            POLICY,
            IndexStore.memory(),
            tmp_path,
            client=client,
            today=date(2026, 10, 17),
            log=lambda _m: None,
        )

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("pypi unreachable")

    fresh = IndexStore.memory()
    with httpx.Client(transport=httpx.MockTransport(down)) as client:
        report = ingest_package(SPEC, POLICY, fresh, tmp_path, client=client, log=lambda _m: None)
    assert "PyPI unavailable" in report.failed["*"]
    assert [r["version"] for r in fresh.releases("fakepkg")] == ["1.0.0", "2.0.0"]


def test_unindexed_package_answers_gracefully():
    store = IndexStore.memory()
    dt = DepTime(store, Coverage(POLICY, (SPEC,)))
    h = dt.symbol_history("fakepkg", "Client")
    assert h.indexed is False and "not indexed" in h.note


TODAY = date(2026, 10, 17)


def _quiet(_message: str) -> None:
    pass


def _versions(store: IndexStore) -> list[str]:
    return [r["version"] for r in store.releases("fakepkg")]


def _full_ingest(store: IndexStore, cache_dir) -> None:
    with _client() as client:
        ingest_package(SPEC, POLICY, store, cache_dir, client=client, today=TODAY, log=_quiet)


def test_failed_retry_keeps_an_indexed_release(tmp_path):
    """I-02: one failed download (and no cached snapshot) must not delete a release that is already indexed."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path / "a")
    with _client(only=("fakepkg-1.0.0-py3-none-any.whl",)) as client:  # fresh cache; 2.0.0 download fails
        report = ingest_package(SPEC, POLICY, store, tmp_path / "b", client=client, today=TODAY, log=_quiet)
    assert _versions(store) == ["1.0.0", "2.0.0"]
    assert "2.0.0" in report.failed and report.carried == ["2.0.0"]
    res = DepTime(store, Coverage(POLICY, (SPEC,))).explain_error(
        "TypeError: Client.__init__() got an unexpected keyword argument 'proxies'", {"fakepkg": "2.0.0"}
    )
    assert res.findings[0].issue == "param_removed"


def test_cached_snapshot_for_other_import_names_is_rebuilt(tmp_path):
    """A coverage.toml edit to import_names must reach every cached release, or its names look "added" later."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    wider = PackageSpec(name="fakepkg", import_names=("fakepkg", "fakepkg_hooks"), tier="B")
    with _client() as client:
        report = ingest_package(wider, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).import_names == [
        "fakepkg",
        "fakepkg_hooks",
    ]


def test_cached_snapshot_with_other_namespace_skips_is_rebuilt(tmp_path):
    """DT-DATA-23: a coverage.toml edit to `namespace_skip` changes what is loaded, like `import_names`."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    skipping = PackageSpec(
        name="fakepkg", import_names=("fakepkg",), tier="B", namespace_skip=("fakepkg.vendor",)
    )
    with _client() as client:
        report = ingest_package(skipping, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).namespace_skip == ["fakepkg.vendor"]


def test_cached_snapshot_with_other_served_rules_is_rebuilt(tmp_path):
    """DT-DATA-52: coverage.toml's `served` rules change what a snapshot binds, so an edit rebuilds it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    rule = ServedRule(file="fakepkg/__init__.py", when="x", modules=("fakepkg",), ending="Client", add="Fast")
    serving = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", served=(rule,))
    with _client() as client:
        report = ingest_package(serving, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).served == [rule.as_dict()]


def test_cached_snapshot_with_other_internal_names_is_rebuilt(tmp_path):
    """DT-DATA-62: coverage.toml's `internal_names` change what a snapshot records, so an edit rebuilds it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    private = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", internal_names=("_fakepkg",))
    with _client() as client:
        report = ingest_package(private, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).internal_names == ["_fakepkg"]


def test_cached_snapshot_with_other_no_params_is_rebuilt(tmp_path):
    """DT-DATA-88: coverage.toml's `no_params` change what a snapshot records, so an edit rebuilds it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    stubbed = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", no_params=("fakepkg._rust",))
    with _client() as client:
        report = ingest_package(stubbed, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).no_params == ["fakepkg._rust"]


def test_cached_snapshot_with_other_dropped_kwargs_is_rebuilt(tmp_path):
    """DT-DATA-106: coverage.toml's `dropped_kwargs` change what a snapshot records, so an edit rebuilds it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    rule = DroppedKwargsRule("check", "fakepkg/v.py", r'pop\("{kwarg}"', ("proxies",), ("get",), "ignored")
    dropping = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", dropped_kwargs=(rule,))
    with _client() as client:
        report = ingest_package(dropping, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).dropped_kwargs == [rule.as_dict()]
    with _client() as client:  # the same rule again: kept
        report = ingest_package(dropping, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.built == []


def test_cached_snapshot_with_other_name_makers_is_rebuilt(tmp_path):
    """DT-DATA-103: coverage.toml's `name_makers` change what a snapshot records, so an edit rebuilds it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    made = PackageSpec(name="fakepkg", import_names=("fakepkg",), tier="B", name_makers=("fakepkg.Meta",))
    with _client() as client:
        report = ingest_package(made, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    assert ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0")).name_makers == ["fakepkg.Meta"]


def test_switching_a_package_to_own_members_rebuilds_its_snapshots(tmp_path):
    """DT-DATA-16: `own_members` changes what a snapshot records, so a cached one of the other kind is rebuilt."""
    store = IndexStore.memory()
    with _client() as client:
        ingest_package(CLASSIC, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert not store.stores_own_members("fakepkg")
    with _client() as client:
        report = ingest_package(SPEC, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.cached == [] and report.built == ["1.0.0", "2.0.0"]
    snap = ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "1.0.0"))
    assert snap.own_members and snap.classes
    assert store.stores_own_members("fakepkg")
    assert store.conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "2"


def test_a_release_carried_from_rows_stored_the_other_way_answers_the_same(tmp_path):
    """DT-DATA-49: the first build after a package switches to own members carries a release that fails to build
    from the index's rows, which store every member under every class. Its members mustn't read removed."""
    classic = IndexStore.memory()
    with _client() as client:
        ingest_package(CLASSIC, POLICY, classic, tmp_path / "a", client=client, today=TODAY, log=_quiet)
    mixed = IndexStore.memory()
    with _client() as client:
        ingest_package(CLASSIC, POLICY, mixed, tmp_path / "b", client=client, today=TODAY, log=_quiet)
    with _client(only=("fakepkg-1.0.0-py3-none-any.whl",)) as client:  # fresh cache; 2.0.0 download fails
        report = ingest_package(SPEC, POLICY, mixed, tmp_path / "c", client=client, today=TODAY, log=_quiet)
    assert report.carried == ["2.0.0"] and mixed.stores_own_members("fakepkg")
    # The events diff_versions reads: not `added` and `removed` on `Client.__init__` in 2.0.0.
    stored = "SELECT path, ordinal, prev_ordinal, kind, detail FROM events ORDER BY path, ordinal, kind"
    assert [tuple(r) for r in mixed.conn.execute(stored)] == [tuple(r) for r in classic.conn.execute(stored)]
    paths = [r[0] for r in classic.conn.execute("SELECT DISTINCT path FROM spans")]
    assert any(p.startswith("fakepkg.Client.") for p in paths)
    span = ("first_ordinal", "last_ordinal", "kind", "canonical", "params", "deprecated", "deprecated_params")
    for path in paths:
        assert [[r[c] for c in span] for r in mixed.spans("fakepkg", path)] == [
            [r[c] for c in span] for r in classic.spans("fakepkg", path)
        ], path
        assert [(r["ordinal"], r["kind"], r["detail"]) for r in mixed.events("fakepkg", path)] == [
            (r["ordinal"], r["kind"], r["detail"]) for r in classic.events("fakepkg", path)
        ], path


def test_versions_run_adds_to_indexed_releases(tmp_path):
    """I-02: `ingest --versions 2.0.0` adds 2.0.0; it doesn't narrow the package to it."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path / "a")
    with _client() as client:
        report = ingest_package(
            SPEC, POLICY, store, tmp_path / "b", versions=["2.0.0"], client=client, log=_quiet
        )
    assert _versions(store) == ["1.0.0", "2.0.0"]
    assert report.built == ["2.0.0"] and report.carried == ["1.0.0"]


def test_snapshot_rebuilt_from_index_matches_cached_snapshot(tmp_path):
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    for version in ("1.0.0", "2.0.0"):
        cached = ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", version))
        rebuilt = store.snapshot_at(SPEC, version)
        assert rebuilt.symbols == cached.symbols and len(rebuilt.errors) == len(cached.errors)


def _cli_home(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPTIME_HOME", str(tmp_path))
    monkeypatch.delenv("DEPTIME_INDEX_PATH", raising=False)
    monkeypatch.delenv("DEPTIME_CACHE_DIR", raising=False)
    calls = []

    def fake_ingest(spec, *args, **kwargs):  # never touches PyPI; rebuilds nothing
        calls.append(spec.name)
        return IngestReport(spec.name, failed={"*": "PyPI unavailable"})

    monkeypatch.setattr("deptime.ingest.pipeline.ingest_package", fake_ingest)
    meta = tmp_path / "index.sqlite.meta.json"
    meta.write_text("{}")  # what `index pull` leaves next to a downloaded index
    return meta, calls


def test_ingest_refuses_a_downloaded_index(tmp_path, monkeypatch):
    """I-02: ingesting into the downloaded index would silently stop its daily updates."""
    meta, calls = _cli_home(tmp_path, monkeypatch)
    assert cli.main(["ingest", "httpx"]) == 2
    assert calls == [] and meta.exists()


def test_ingest_into_downloaded_keeps_it_downloaded_until_something_is_rebuilt(tmp_path, monkeypatch):
    meta, calls = _cli_home(tmp_path, monkeypatch)
    assert cli.main(["ingest", "httpx", "--into-downloaded"]) == 1
    assert calls == ["httpx"] and meta.exists()


def test_ingest_appends_a_coverage_summary(tmp_path, monkeypatch):
    """DT-DATA-01: CI passes $GITHUB_STEP_SUMMARY, so a run's failures show on the workflow's page."""
    _cli_home(tmp_path, monkeypatch)
    summary = tmp_path / "summary.md"
    summary.write_text("earlier step\n")
    assert cli.main(["ingest", "httpx", "--into-downloaded", "--summary", str(summary)]) == 1
    text = summary.read_text()
    assert text.startswith("earlier step\n") and "| httpx |" in text and "PyPI unavailable" in text


def test_coverage_summary_lists_failures_and_packages_below_the_bar():
    """DT-DATA-01: at least 90% of each package's selected releases are indexed; failures are listed."""
    full = IngestReport("full", selected=["1", "2"], cached=["1", "2"])
    kept = IngestReport("kept", selected=["1", "2"], cached=["1"], carried=["2"], failed={"2": "boom"})
    low = IngestReport(
        "low",
        selected=[str(v) for v in range(10)],
        cached=[str(v) for v in range(8)],
        failed={"8": "no cached snapshot (cached-only run)", "9": "ValueError: a | b\nsecond line"},
    )
    down = IngestReport("down", failed={"*": "PyPI unavailable (ConnectError); used 0 cached snapshots"})
    text = coverage_summary([full, kept, low, down])

    assert "12 of 14 selected releases indexed" in text  # `kept` still serves 2 from the existing index
    assert "Below it: low." in text and "| low | 8 of 10 (80.0%) **below 90%** |" in text
    assert "| kept | 2 of 2 (100.0%) |" in text and "`2`: boom" in text
    assert "| full |" not in text  # only packages with something to report get a row
    assert "| down | not counted |" in text and "PyPI unavailable" in text
    assert "a \\| b second line" in text  # one table cell: pipes escaped, newlines folded
    assert "snapshots job" in text  # where to find why a release had no snapshot


def test_ingest_keeps_only_snapshots_on_disk(tmp_path):
    """Wheels and unpacked sources are deleted once analysed (a cold CI build would run out of disk)."""
    with _client(only=("fakepkg-1.0.0-py3-none-any.whl",)) as client:  # 2.0.0 fails mid-run
        report = ingest_package(
            SPEC, POLICY, IndexStore.memory(), tmp_path, client=client, today=TODAY, log=_quiet
        )
    assert report.built == ["1.0.0"] and "2.0.0" in report.failed
    leftovers = [p for p in tmp_path.rglob("*") if p.is_file() and "snapshots" not in p.parts]
    assert leftovers == []
    assert snapshot_path(tmp_path, "fakepkg", "1.0.0").exists()


def test_ingest_memory_does_not_grow_with_release_count(tmp_path, monkeypatch):
    """A cold CI build died holding 100+ litellm snapshots at once; at most a few may be alive (DT-DATA-03)."""
    wheels = {f"fakepkg-{n}.0.0-py3-none-any.whl": _wheel(V2_INIT) for n in range(1, 7)}
    monkeypatch.setattr(sys.modules[__name__], "WHEELS", wheels)
    refs: list[weakref.ref] = []  # ApiSnapshot is an unhashable dataclass, so no WeakSet
    most = 0

    def track(snap):
        nonlocal most
        if snap is not None:
            refs.append(weakref.ref(snap))
            most = max(most, sum(r() is not None for r in refs))
        return snap

    real_build, real_load = pipeline.build_snapshot, ApiSnapshot.load.__func__
    monkeypatch.setattr(pipeline, "build_snapshot", lambda *a, **k: track(real_build(*a, **k)))
    monkeypatch.setattr(ApiSnapshot, "load", classmethod(lambda cls, path: track(real_load(cls, path))))
    for serve_files in (True, False):  # cold run builds every release; warm run reads them all from the cache
        with _client(serve_files=serve_files) as client:
            report = ingest_package(
                SPEC, POLICY, IndexStore.memory(), tmp_path, client=client, today=TODAY, log=_quiet
            )
        assert report.failed == {} and report.stats.releases == 6
    assert most <= 3


def test_lazy_rebuild_matches_eager_rebuild():
    eager, lazy = IndexStore.memory(), IndexStore.memory()
    eager.rebuild_package(HTTPX, SNAPSHOTS, RELEASED_AT)
    items = [LazySnapshot(s.version, lambda s=s: s) for s in reversed(SNAPSHOTS)]
    stats = lazy.rebuild_package(HTTPX, [*items, LazySnapshot("9.9.9", lambda: None)], RELEASED_AT)
    assert stats.releases == len(SNAPSHOTS)  # a snapshot that loads as None is skipped
    for table in ("releases", "spans", "events", "replacements"):
        rows = [sorted(map(tuple, s.conn.execute(f"SELECT * FROM {table}")), key=repr) for s in (eager, lazy)]
        assert rows[0] == rows[1], table


def test_cached_only_never_downloads_and_keeps_published_releases(tmp_path):
    """CI's publish job assembles from the per-package jobs' snapshots; a missing one keeps the indexed copy."""
    store = IndexStore.memory()
    with _client() as client:
        ingest_package(SPEC, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    snapshot_path(tmp_path, "fakepkg", "2.0.0").unlink()  # as if its per-package job had failed
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if str(request.url) == "https://pypi.org/simple/fakepkg/":
            return httpx.Response(200, json=_simple_index())
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = ingest_package(
            SPEC, POLICY, store, tmp_path, client=client, today=TODAY, cached_only=True, log=_quiet
        )
    assert requested == ["https://pypi.org/simple/fakepkg/"]  # the release list only, no artifacts
    assert report.cached == ["1.0.0"] and "2.0.0" in report.failed
    assert report.carried == ["2.0.0"] and report.stats.releases == 2
    assert {r["version"]: r["source_file"] for r in store.releases("fakepkg")} == {
        "1.0.0": "fakepkg-1.0.0-py3-none-any.whl",
        "2.0.0": "fakepkg-2.0.0-py3-none-any.whl",
    }


def _rows(store: IndexStore) -> dict[str, list]:
    """Every table's rows, without the times they were written."""
    columns = {"packages": "name, import_names, tier", "releases": "*", "spans": "*", "events": "*"}
    columns |= {"replacements": "*", "assembly": "*"}
    return {
        table: sorted(map(tuple, store.conn.execute(f"SELECT {cols} FROM {table}")), key=repr)
        for table, cols in columns.items()
    }


def _assemble(store: IndexStore, cache_dir) -> IngestReport:
    """What CI's publish job runs: assemble from cached snapshots only."""
    with _client(serve_files=False) as client:
        return ingest_package(
            SPEC, POLICY, store, cache_dir, client=client, today=TODAY, cached_only=True, log=_quiet
        )


def test_unchanged_package_keeps_its_rows(tmp_path):
    """DT-DATA-41: the nightly assembles only the packages whose snapshots or assembly code changed."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    before = _rows(store)
    assert before["assembly"]  # the rows' fingerprint is stored with them

    report = _assemble(store, tmp_path)
    assert report.unchanged and report.stats is None
    assert report.cached == ["1.0.0", "2.0.0"] and report.failed == {}
    assert _rows(store) == before

    fresh = IndexStore.memory()  # the rows kept are the rows a full assembly writes
    assert _assemble(fresh, tmp_path).stats.releases == 2
    assert _rows(fresh) == before


def test_changed_snapshot_or_assembly_code_rebuilds_the_package(tmp_path, monkeypatch):
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    path = snapshot_path(tmp_path, "fakepkg", "2.0.0")
    snap = ApiSnapshot.load(path)
    snap.symbols["fakepkg.added"] = SymbolRecord(
        "fakepkg.added", "function", "fakepkg._client.added", [], None
    )
    snap.save(path)

    report = _assemble(store, tmp_path)
    assert not report.unchanged and report.stats.releases == 2
    assert store.spans("fakepkg", "fakepkg.added")
    fresh = IndexStore.memory()
    _assemble(fresh, tmp_path)
    assert _rows(store) == _rows(fresh)

    monkeypatch.setattr(pipeline, "assembly_code_digest", lambda: "after an edit to diff.py")
    assert _assemble(store, tmp_path).stats is not None
    assert _assemble(store, tmp_path).unchanged


def test_rows_not_assembled_from_snapshots_alone_are_always_rebuilt(tmp_path):
    """Any doubt rebuilds: a release carried over from the index, or a `--versions` run, stores no fingerprint."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path / "a")
    with _client() as client:
        ingest_package(SPEC, POLICY, store, tmp_path / "a", versions=["2.0.0"], client=client, log=_quiet)
    assert _assemble(store, tmp_path / "a").stats is not None

    snapshot_path(tmp_path / "a", "fakepkg", "2.0.0").unlink()  # its per-package job failed tonight
    for _ in range(2):
        report = _assemble(store, tmp_path / "a")
        assert report.carried == ["2.0.0"] and report.stats.releases == 2


def test_assembly_digest_covers_the_code_that_assembles():
    """An import the assembly code adds must join ASSEMBLY_SOURCES, or an edit to it would keep stale rows."""
    covered = {
        "deptime." + source.removesuffix(".py").replace("/", ".")
        for source in pipeline.ASSEMBLY_SOURCES
        if source.endswith(".py")
    }
    # Only their results reach the fingerprint: the selected releases, their files and dates, the package spec.
    inputs_only = {"deptime.config", "deptime.ingest.pypi"}
    allowed = covered | inputs_only
    root = resources.files("deptime")
    for module in sorted(covered):
        tree = ast.parse(root.joinpath(module.removeprefix("deptime.").replace(".", "/") + ".py").read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [a.name for a in node.names if a.name.split(".")[0] == "deptime"]
            elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "deptime":
                assert node.level == 0, module
                # `from deptime.ingest import pypi` imports a module; `from deptime.config import X`, names.
                if node.module in allowed:
                    continue
                imported = [f"{node.module}.{a.name}" for a in node.names]
            else:
                continue
            for name in imported:
                assert name in allowed, f"{module} imports {name}"
    assert "index/schema.sql" in pipeline.ASSEMBLY_SOURCES


def test_snapshots_only_leaves_the_index_alone(tmp_path):
    """CI's per-package jobs only build snapshots; the publish job assembles them (DT-DATA-41)."""
    store = IndexStore.memory()
    with _client() as client:
        report = ingest_package(
            SPEC, POLICY, store, tmp_path, client=client, today=TODAY, assemble=False, log=_quiet
        )
    assert report.built == ["1.0.0", "2.0.0"] and report.stats is None
    assert _versions(store) == [] and snapshot_path(tmp_path, "fakepkg", "2.0.0").exists()


def test_ingest_cli_snapshots_only_and_kept_rows(tmp_path, monkeypatch):
    meta, _calls = _cli_home(tmp_path, monkeypatch)
    seen: dict = {}

    def unchanged(spec, *args, **kwargs):
        seen.update(kwargs)
        return IngestReport(spec.name, selected=["1"], cached=["1"], unchanged=True)

    monkeypatch.setattr("deptime.ingest.pipeline.ingest_package", unchanged)
    assert cli.main(["ingest", "httpx", "--into-downloaded", "--snapshots-only"]) == 0
    assert seen["assemble"] is False
    assert not meta.exists()  # kept rows still stamp `built_at`: the index is no longer the downloaded file


def test_coverage_summary_counts_unchanged_packages():
    same = IngestReport("same", selected=["1"], cached=["1"], unchanged=True)
    text = coverage_summary([same, IngestReport("new", selected=["1", "2"], cached=["1", "2"])])
    assert "1 of 2 packages were unchanged since the index was last assembled and kept their rows." in text


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


def _wrapper(name: str, version: str, *requires: str) -> bytes:
    """A wheel with no code: only metadata that requires other distributions (fastmcp 3.3+, typer-cli)."""
    lines = [f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"]
    lines += [f"Requires-Dist: {r}\n" for r in requires]
    return _zip({f"{name.replace('-', '_')}-{version}.dist-info/METADATA": "".join(lines)})


WRAPPED = PackageSpec(name="wrapped", import_names=("wrapped",), tier="B")
WRAPPED_PROJECTS = {
    "wrapped": {
        "wrapped-1.0.0-py3-none-any.whl": _zip({"wrapped/__init__.py": "class Old:\n    pass\n"}),
        # typer 0.12.0 pins typer-cli (empty too) before typer-slim (the code), both at its own version. A pin
        # at another version comes after them, wherever the metadata lists it.
        "wrapped-2.0.0-py3-none-any.whl": _wrapper(
            "wrapped",
            "2.0.0",
            "wrapped-ai==1.5.0",
            "wrapped-cli (==2.0.0)",
            "wrapped-slim[server]==2.0.0",
            "rich>=13",
        ),
        # dspy 0.1.5 ships only `dspy_dummy` and pins dspy-ai==2.4.5, whose `dspy` installing it imports (DT-DATA-63).
        "wrapped-3.0.0-py3-none-any.whl": _wrapper(
            "wrapped", "3.0.0", "wrapped-gone==1.0.0", "wrapped-cli==2.0.0", "wrapped-ai (==1.5.0)"
        ),
    },
    "wrapped-ai": {
        "wrapped_ai-1.5.0-py3-none-any.whl": _zip(
            {
                "wrapped/__init__.py": "class Ai:\n    pass\n",
                "wrapped_ai-1.5.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: wrapped-ai\nVersion: 1.5.0\n"
                "Requires-Dist: rich>=13\n",
            }
        )
    },
    "wrapped-cli": {
        "wrapped_cli-2.0.0-py3-none-any.whl": _wrapper("wrapped-cli", "2.0.0", "wrapped-slim==2.0.0")
    },
    "wrapped-slim": {
        "wrapped_slim-2.0.0-py3-none-any.whl": _zip(
            {
                "wrapped/__init__.py": "class New:\n    pass\n",
                "wrapped_slim-2.0.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: wrapped-slim\n"
                "Version: 2.0.0\nRequires-Dist: httpx>=0.27\n",
            }
        )
    },
}


def _wrapped_client() -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for project, wheels in WRAPPED_PROJECTS.items():
            if url == f"https://pypi.org/simple/{project}/":
                return httpx.Response(200, json=_project_page(project, wheels))
            if (name := url.rsplit("/", 1)[-1]) in wheels:
                return httpx.Response(200, content=wheels[name])
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_wrapper_release_is_analysed_from_the_distribution_it_pins(tmp_path):
    """DT-DATA-17: fastmcp 3.3+ is an empty wheel that pins fastmcp-slim at the same version. DT-DATA-63: dspy
    0.1.5 is one that pins dspy-ai at another version, 2.4.5."""
    store = IndexStore.memory()
    with _wrapped_client() as client:
        report = ingest_package(WRAPPED, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.built == ["1.0.0", "2.0.0", "3.0.0"] and report.failed == {}
    assert "wrapped.New" in ApiSnapshot.load(snapshot_path(tmp_path, "wrapped", "2.0.0")).symbols
    # Not on PyPI (wrapped-gone), and without the code (wrapped-cli): the next pin is tried.
    assert "wrapped.Ai" in ApiSnapshot.load(snapshot_path(tmp_path, "wrapped", "3.0.0")).symbols
    expected = {
        "1.0.0": "wrapped-1.0.0-py3-none-any.whl",
        "2.0.0": "wrapped_slim-2.0.0-py3-none-any.whl",
        "3.0.0": "wrapped_ai-1.5.0-py3-none-any.whl",
    }
    assert {r["version"]: r["source_file"] for r in store.releases("wrapped")} == expected
    # The analysed code's requirements (DT-DATA-14): the pinned distribution's; 1.0.0's wheel has no metadata.
    requires = {"1.0.0": None, "2.0.0": '["httpx>=0.27"]', "3.0.0": '["rich>=13"]'}
    assert {r["version"]: r["requires"] for r in store.releases("wrapped")} == requires
    assert ApiSnapshot.load(snapshot_path(tmp_path, "wrapped", "2.0.0")).requires == ["httpx>=0.27"]
    assert [p for p in tmp_path.rglob("*") if p.is_file() and "snapshots" not in p.parts] == []

    # CI's publish job assembles from cached snapshots and records the same source files.
    fresh = IndexStore.memory()
    with _wrapped_client() as client:
        again = ingest_package(
            WRAPPED, POLICY, fresh, tmp_path, client=client, today=TODAY, cached_only=True, log=_quiet
        )
    assert again.cached == ["1.0.0", "2.0.0", "3.0.0"]
    assert {r["version"]: r["source_file"] for r in fresh.releases("wrapped")} == expected
    assert {r["version"]: r["requires"] for r in fresh.releases("wrapped")} == requires

    # Answers for 3.0.0 say whose code they read; 2.0.0's same-version wrapper needs no word.
    dt = DepTime(store, Coverage(POLICY, (WRAPPED,)))
    said = "wrapped 3.0.0 has no code of its own: it requires wrapped-ai==1.5.0"
    checked = dt.check_symbols("wrapped", "3.0.0", [SymbolQuery(path="wrapped.Ai")])
    assert checked.results[0].status == "present" and said in checked.note
    assert dt.check_symbols("wrapped", "2.0.0", [SymbolQuery(path="wrapped.New")]).note is None
    assert said in dt.diff_versions("wrapped", "2.0.0", "3.0.0").note
    assert said in dt.symbol_history("wrapped", "wrapped.Ai").note
    assert dt.symbol_history("wrapped", "wrapped.Old").note is None


MIRROR = PackageSpec(name="mirror", import_names=("mirror",), tier="A")
MIRROR_META = "mirror-2.0.0.dist-info/METADATA"
MIRROR_PROJECTS = {
    "mirror": {
        "mirror-1.0.0-py3-none-any.whl": _zip(
            {
                "mirror/__init__.py": "",
                "mirror/types.py": "class Tool:\n    inputSchema: dict = {}\n    name: str = ''\n",
            }
        ),
        # mcp 2.x: `mcp.types` is a star import of the `mcp-types` distribution, pinned at the same version.
        "mirror-2.0.0-py3-none-any.whl": _zip(
            {
                "mirror/__init__.py": "",
                "mirror/types.py": "from mirror_types import *\nfrom mirror_types import __all__ as __all__\n",
                MIRROR_META: "Metadata-Version: 2.1\nName: mirror\nVersion: 2.0.0\n"
                "Requires-Dist: other-types==2.0.0\nRequires-Dist: mirror-types==2.0.0\n",
            }
        ),
    },
    "mirror-types": {
        "mirror_types-2.0.0-py3-none-any.whl": _zip(
            {
                "mirror_types/__init__.py": "from mirror_types._t import Tool\n__all__ = ['Tool']\n",
                "mirror_types/_t.py": "class Tool:\n    input_schema: dict = {}\n    name: str = ''\n",
            }
        )
    },
    # Pinned first, but without a module the release star-imports: fetched, and not analysed.
    "other-types": {"other_types-2.0.0-py3-none-any.whl": _zip({"other_types/__init__.py": "X = 1\n"})},
}


def test_a_pinned_distribution_the_release_star_imports_is_analysed_with_it(tmp_path):
    """DT-DATA-56: mcp 2.x's `mcp.types` is `from mcp_types import *`; 1.x -> 2.x shows only what really changed."""
    fetched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for project, wheels in MIRROR_PROJECTS.items():
            if url == f"https://pypi.org/simple/{project}/":
                return httpx.Response(200, json=_project_page(project, wheels))
            if (name := url.rsplit("/", 1)[-1]) in wheels:
                fetched.append(name)
                return httpx.Response(200, content=wheels[name])
        return httpx.Response(404)

    store = IndexStore.memory()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report = ingest_package(MIRROR, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert report.built == ["1.0.0", "2.0.0"] and report.failed == {}
    snap = ApiSnapshot.load(snapshot_path(tmp_path, "mirror", "2.0.0"))
    assert snap.sibling_files == ["mirror_types-2.0.0-py3-none-any.whl"] and snap.star_sources == {}
    assert (snap.symbols["mirror.types.Tool"].kind, snap.symbols["mirror.types.Tool"].canonical) == (
        "class",
        "mirror_types._t.Tool",
    )
    assert fetched[2:] == ["other_types-2.0.0-py3-none-any.whl", "mirror_types-2.0.0-py3-none-any.whl"]
    assert [p for p in tmp_path.rglob("*") if p.is_file() and "snapshots" not in p.parts] == []

    dt = DepTime(store, Coverage(POLICY, (MIRROR,)))
    events = {(e.path, e.kind) for e in dt.diff_versions("mirror", "1.0.0", "2.0.0").events}
    assert events == {("mirror.types.Tool.inputSchema", "removed")}  # not `Tool`, nor `Tool.name`
    got = dt.check_symbols("mirror", "2.0.0", [SymbolQuery(path="mirror.types.Tool.input_schema")]).results[0]
    assert got.status == "present"
    renamed = dt.symbol_history("mirror", "mirror.types.Tool.inputSchema").replacements
    assert [(r.target, r.confidence) for r in renamed] == [("mirror.types.Tool.input_schema", 0.8)]


def test_a_release_yanked_after_it_was_indexed_is_dropped(tmp_path):
    """DT-DATA-04: yanked on PyPI after a run indexed it, a release leaves the index at the next rebuild, from
    the snapshot cache too (CI's assembly), and isn't kept as if its build had failed."""
    store = IndexStore.memory()
    with _client() as client:
        ingest_package(SPEC, POLICY, store, tmp_path, client=client, today=TODAY, log=_quiet)
    assert [r["version"] for r in store.releases("fakepkg")] == ["1.0.0", "2.0.0"]

    def yanked(request: httpx.Request) -> httpx.Response:
        page = _simple_index()
        for f in page["files"]:
            f["yanked"] = f["filename"].startswith("fakepkg-2.0.0") and "broken build"
        return httpx.Response(200, json=page)

    for cached_only in (True, False):
        with httpx.Client(transport=httpx.MockTransport(yanked)) as client:
            report = ingest_package(
                SPEC, POLICY, store, tmp_path, client=client, today=TODAY, cached_only=cached_only, log=_quiet
            )
        assert report.selected == ["1.0.0"] and report.failed == {} and report.carried == []
        assert [r["version"] for r in store.releases("fakepkg")] == ["1.0.0"]


def test_the_summary_says_which_releases_are_past_the_freshness_bound():
    """DT-DATA-04: a selected release is indexed within 24 h of its upload."""
    now = datetime(2026, 11, 5, 12, tzinfo=UTC)
    fresh = IngestReport(
        "fresh",
        selected=["1", "2"],
        cached=["1", "2"],
        uploaded={"1": "2026-10-01T00:00:00+00:00", "2": "2026-11-05T09:00:00+00:00"},
    )
    text = coverage_summary([fresh], now=now)
    assert (
        "Freshness (bound: 24 h from upload): Every selected release uploaded more than 24 h before this run is "
        "indexed, up to each package's newest. The newest indexed release is fresh 2, uploaded 3 h before it."
        in text
    )
    late = IngestReport(
        "late",
        selected=["1", "2", "3"],
        cached=["1"],
        failed={"2": "boom", "3": "no cached snapshot (cached-only run)"},
        uploaded={
            "1": "2026-10-01T00:00:00+00:00",
            "2": "2026-11-04T02:00:00+00:00",
            "3": "2026-11-05T11:00:00+00:00",
        },
    )
    text = coverage_summary([fresh, late], now=now)
    # Release 3 failed too, but is within the bound.
    assert (
        "**1 release newer than its package's newest indexed one was uploaded more than 24 h before this run**: "
        "late 2 (34 h)." in text
    )
    # An old release that never builds (dspy 0.1.5) isn't a freshness miss once a newer one is indexed.
    old = IngestReport(
        "old",
        selected=["0.1", "2.0"],
        cached=["2.0"],
        failed={"0.1": "no module"},
        uploaded={"0.1": "2024-01-01T00:00:00+00:00", "2.0": "2026-10-01T00:00:00+00:00"},
    )
    assert "Every selected release uploaded more than 24 h" in coverage_summary([fresh, old], now=now)


def _pypi_down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("pypi unreachable")


@pytest.fixture
def no_retry_wait(monkeypatch):
    monkeypatch.setattr(pypi, "RETRY_WAITS", (0, 0))


def test_a_cached_snapshot_cut_short_is_a_cache_miss(tmp_path):
    """C1: a job killed while saving a snapshot, or a full disk, left a truncated file that every later run failed
    on, at the same release. It now reads as not cached: CI's assembly keeps the indexed copy, and a run that
    fetches artifacts builds it again."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    path = snapshot_path(tmp_path, "fakepkg", "2.0.0")
    path.write_bytes(path.read_bytes()[:40])

    report = _assemble(store, tmp_path)
    assert report.cached == ["1.0.0"] and report.carried == ["2.0.0"] and list(report.failed) == ["2.0.0"]
    assert _versions(store) == ["1.0.0", "2.0.0"]

    with _client() as client:
        rebuilt = ingest_package(
            SPEC, POLICY, store, tmp_path, client=client, today=TODAY, assemble=False, log=_quiet
        )
    assert rebuilt.built == ["2.0.0"] and rebuilt.failed == {}
    assert ApiSnapshot.load(path).version == "2.0.0"


def test_a_snapshot_save_that_fails_leaves_the_file_it_replaces(tmp_path, monkeypatch):
    """C1: a snapshot is written beside its file and moved into place, so a save cut short never leaves half of
    one where the cache looks."""
    path = snapshot_path(tmp_path, "fakepkg", "1.0.0")
    ApiSnapshot(package="fakepkg", version="1.0.0", import_names=["fakepkg"]).save(path)
    before = path.read_bytes()

    def disk_full(obj, fh, **kwargs):
        fh.write('{"package": "fakepkg", "symbols": [')
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("deptime.ingest.snapshot.json.dump", disk_full)
    with pytest.raises(OSError):
        ApiSnapshot(package="fakepkg", version="1.0.0", import_names=["other"]).save(path)
    assert path.read_bytes() == before
    assert [p.name for p in path.parent.iterdir()] == ["1.0.0.json.gz"]


def test_a_pypi_outage_keeps_the_indexed_releases_and_adds_no_other(tmp_path, no_retry_wait):
    """C2: without PyPI's release list, a cached snapshot can't be told selected from yanked or out of policy, so
    an outage rebuilds the releases the index already has, never every snapshot on disk."""
    store = IndexStore.memory()
    _full_ingest(store, tmp_path)
    before = {r["version"]: (r["released_at"], r["source_file"]) for r in store.releases("fakepkg")}
    yanked = ApiSnapshot.load(snapshot_path(tmp_path, "fakepkg", "2.0.0"))
    yanked.version = "3.0.0"
    yanked.save(snapshot_path(tmp_path, "fakepkg", "3.0.0"))

    with httpx.Client(transport=httpx.MockTransport(_pypi_down)) as client:
        report = ingest_package(SPEC, POLICY, store, tmp_path, client=client, log=_quiet)
    assert "PyPI unavailable" in report.failed["*"] and report.stats.releases == 2
    assert {r["version"]: (r["released_at"], r["source_file"]) for r in store.releases("fakepkg")} == before

    # An index without the package takes the snapshots on disk, but only those built as the spec says today.
    yanked.format -= 1
    yanked.save(snapshot_path(tmp_path, "fakepkg", "3.0.0"))
    fresh = IndexStore.memory()
    with httpx.Client(transport=httpx.MockTransport(_pypi_down)) as client:
        ingest_package(SPEC, POLICY, fresh, tmp_path, client=client, log=_quiet)
    assert _versions(fresh) == ["1.0.0", "2.0.0"]


def test_the_release_list_is_asked_for_again_after_a_pypi_error(tmp_path, no_retry_wait):
    """C2: one 503 from PyPI no longer sends a package down the outage path; a 404 is an answer, not retried."""
    asked: list[str] = []

    def flaky(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        asked.append(url)
        if url == "https://pypi.org/simple/fakepkg/":
            return httpx.Response(503) if asked.count(url) == 1 else httpx.Response(200, json=_simple_index())
        name = url.rsplit("/", 1)[-1]
        return httpx.Response(200, content=WHEELS[name]) if name in WHEELS else httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(flaky)) as client:
        report = ingest_package(
            SPEC, POLICY, IndexStore.memory(), tmp_path, client=client, today=TODAY, log=_quiet
        )
        assert report.failed == {} and report.built == ["1.0.0", "2.0.0"]
        assert asked.count("https://pypi.org/simple/fakepkg/") == 2
        with pytest.raises(httpx.HTTPStatusError):
            pypi.fetch_releases("nosuchpkg", client)
    assert asked.count("https://pypi.org/simple/nosuchpkg/") == 1


def test_untrusted_text_in_a_failure_stays_on_one_log_line(tmp_path, monkeypatch, capsys):
    """C6: an exception can quote an archive member's name, and a line break in it could start a GitHub Actions
    workflow command (`::add-mask::`, `::error::`) in the build's log."""
    forged = "bad member a.py\n::add-mask::x\r\n::error::forged"

    def explode(*args, **kwargs):
        raise ValueError(forged)

    lines: list[str] = []
    monkeypatch.setattr(pipeline, "_build", explode)
    with _client() as client:
        report = ingest_package(
            SPEC, POLICY, IndexStore.memory(), tmp_path, client=client, today=TODAY, log=lines.append
        )
    assert (
        report.failed["1.0.0"] == f"ValueError: {forged}"
    )  # kept as it was for the summary, which escapes it
    failed = [line for line in lines if "FAILED" in line]
    assert len(failed) == 2 and all("\n" not in line and "\r" not in line for line in lines)
    assert "a.py\\n::add-mask::x\\r\\n::error::forged" in failed[0]

    # A whole package's failure, reported by the command.
    _cli_home(tmp_path, monkeypatch)
    monkeypatch.setattr("deptime.ingest.pipeline.ingest_package", explode)
    assert cli.main(["ingest", "httpx", "--into-downloaded"]) == 1
    assert not any(line.startswith("::") for line in capsys.readouterr().err.splitlines())


def _sdist(names: list[str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name in names:
            data = b"def ok():\n    pass\n"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_extraction_skips_member_names_with_control_characters(tmp_path):
    """C6: a member name with a line break could reach the log through a parser's warning; no module has one."""
    names = ["pkg-1.0/pkg/__init__.py", "pkg-1.0/pkg/a\n::error::forged.py", "pkg-1.0/pkg/b\x1b[31m.py"]
    sdist = tmp_path / "pkg-1.0.tar.gz"
    sdist.write_bytes(_sdist(names))
    root = pypi.extract(sdist, tmp_path / "sdist")
    assert sorted(p.name for p in (root / "pkg").iterdir()) == ["__init__.py"]

    wheel = tmp_path / "pkg-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as zf:
        for name in names:
            zf.writestr(name.removeprefix("pkg-1.0/"), "def ok():\n    pass\n")
    root = pypi.extract(wheel, tmp_path / "wheel")
    assert sorted(p.name for p in (root / "pkg").iterdir()) == ["__init__.py"]


@pytest.mark.parametrize("bad", ["httpx", "httpx==", "==0.28.1", "=="])
def test_explain_installed_without_equals_exits_2(bad, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["explain", "--installed", bad])
    assert exc.value.code == 2
    assert f"expected PKG==VER, got {bad!r}" in capsys.readouterr().err


def test_explain_installed_valid_pin(tmp_path, monkeypatch):
    tb = tmp_path / "tb.txt"
    tb.write_text("TypeError: x\n")
    seen: dict = {}

    class FakeDt:
        def explain_error(self, text, installed, freeze, min_confidence):
            seen["installed"] = installed

            class Out:
                def model_dump_json(self, **kwargs):
                    return "{}"

            return Out()

    monkeypatch.setattr(cli, "_dt", lambda _settings: FakeDt())
    assert cli.main(["explain", "--file", str(tb), "--installed", "httpx==0.28.1"]) == 0
    assert seen["installed"] == {"httpx": "0.28.1"}
