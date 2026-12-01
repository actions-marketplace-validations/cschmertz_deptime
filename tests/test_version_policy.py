from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
from packaging.version import Version

from deptime.config import VersionPolicy, load_coverage
from deptime.ingest.pypi import (
    Release,
    ReleaseFile,
    exact_pins,
    parse_simple_index,
    pick_file,
    project_urls,
    requires_dist,
    same_version_pins,
    select_versions,
)


def _rel(v: str, day: str, *, yanked: bool = False, files: tuple[ReleaseFile, ...] | None = None) -> Release:
    f = ReleaseFile(
        f"pkg-{v}-py3-none-any.whl",
        "https://x",
        None,
        datetime.fromisoformat(day).replace(tzinfo=UTC),
        yanked,
        "wheel",
        True,
    )
    return Release(Version(v), files or (f,))


POLICY = VersionPolicy(
    since=date(2023, 1, 1), recent_months=12, include_prereleases=False, include_yanked=False
)


def test_selects_series_endpoints_and_recent_releases():
    releases = [
        _rel("1.0.0", "2022-01-01"),
        _rel("1.0.5", "2022-06-01"),  # series ended before `since` -> skipped
        _rel("1.1.0", "2022-12-01"),
        _rel("1.1.1", "2023-02-01"),
        _rel("1.1.2", "2023-03-01"),  # 1.1 series active after since -> first (1.1.0) + last (1.1.2)
        _rel("2.0.0", "2025-11-01"),
        _rel("2.0.1", "2026-02-01"),  # recent -> included
        _rel("2.0.2", "2026-05-01"),
        _rel("2.1.0rc1", "2026-06-01"),  # pre-release -> excluded
        _rel("2.0.3", "2026-07-01", yanked=True),  # yanked -> excluded
    ]
    got = [str(r.version) for r in select_versions(releases, POLICY, today=date(2026, 10, 17))]
    assert got == ["1.1.0", "1.1.2", "2.0.0", "2.0.1", "2.0.2"]


def test_whole_series_selects_every_release_of_an_active_series():
    # DT-DATA-19: a patch-level break inside an older series (sqlalchemy 1.4.29, from 2021) needs both neighbours.
    releases = [
        _rel("1.0.0", "2022-01-01"),
        _rel("1.0.5", "2022-06-01"),  # series ended before `since` -> still skipped
        _rel("1.1.0", "2021-12-01"),
        _rel("1.1.1", "2022-02-01"),  # before `since`, but its series is active after it -> included
        _rel("1.1.2", "2023-03-01"),
        _rel("1.2.0rc1", "2023-04-01"),  # pre-release -> excluded
        _rel("1.1.3", "2023-05-01", yanked=True),  # yanked -> excluded
    ]
    policy = replace(POLICY, recent_months=0, whole_series=True)
    got = [str(r.version) for r in select_versions(releases, policy, today=date(2026, 10, 17))]
    assert got == ["1.1.0", "1.1.1", "1.1.2"]
    assert policy.describe().startswith("every release of every minor series active since 2023-01-01;")


def test_coverage_file_sets_whole_series(tmp_path):
    cov = tmp_path / "coverage.toml"
    cov.write_text('[policy]\nsince = "2023-01-01"\nwhole_series = true\n')
    assert load_coverage(cov).policy.whole_series
    cov.write_text('[policy]\nsince = "2023-01-01"\n')
    assert not load_coverage(cov).policy.whole_series  # absent: first and last release only, as before


def test_coverage_file_sets_no_params(tmp_path):
    # DT-DATA-88: the modules whose callables are recorded without their parameters.
    cov = tmp_path / "coverage.toml"
    cov.write_text('[[package]]\nname = "cg"\nno_params = ["cg._rust"]\n\n[[package]]\nname = "other"\n')
    assert load_coverage(cov).get("cg").no_params == ("cg._rust",)
    assert load_coverage(cov).get("other").no_params == ()
    assert load_coverage().get("cryptography").no_params == ("cryptography.hazmat.bindings._rust",)


def test_coverage_file_sets_dropped_kwargs(tmp_path):
    # DT-DATA-106: keywords a decorator takes and drops with a warning; `when` must say where each is dropped.
    cov = tmp_path / "coverage.toml"
    rule = (
        '[[package.dropped_kwargs]]\ndecorator = "check"\nfile = "hub/v.py"\nwhen = \'pop\\("{kwarg}"\'\n'
        'kwargs = ["proxies"]\nfunctions = ["download", "Api.download"]\nmessage = "`{kwarg}` is ignored"\n'
    )
    cov.write_text(f'[[package]]\nname = "hub"\n{rule}\n[[package]]\nname = "other"\n')
    (got,) = load_coverage(cov).get("hub").dropped_kwargs
    assert (got.kwargs, got.functions, got.when) == (
        ("proxies",),
        ("download", "Api.download"),
        'pop\\("{kwarg}"',
    )
    assert load_coverage(cov).get("other").dropped_kwargs == ()
    cov.write_text(f'[[package]]\nname = "hub"\n{rule.replace("{kwarg}", "proxies", 1)}')
    with pytest.raises(ValueError, match=r"needs `\{kwarg\}`"):
        load_coverage(cov)
    shipped = load_coverage().get("huggingface-hub").dropped_kwargs
    assert {k for r in shipped for k in r.kwargs} == {
        "proxies",
        "resume_download",
        "force_filename",
        "local_dir_use_symlinks",
    }
    assert all(r.decorator == "validate_hf_hub_args" for r in shipped)


def test_pick_file_prefers_pure_wheel_then_any_wheel_then_sdist():
    t = datetime(2026, 1, 1, tzinfo=UTC)
    sdist = ReleaseFile("pkg-1.0.tar.gz", "u", None, t, False, "sdist")
    plat = ReleaseFile("pkg-1.0-cp312-cp312-manylinux_2_17_x86_64.whl", "u", None, t, False, "wheel")
    pure = ReleaseFile("pkg-1.0-py3-none-any.whl", "u", None, t, False, "wheel", True)
    assert pick_file(Release(Version("1.0"), (sdist, plat, pure))) is pure
    assert pick_file(Release(Version("1.0"), (sdist, plat))) is plat
    assert pick_file(Release(Version("1.0"), (sdist,))) is sdist


def test_parse_simple_index_groups_files_by_version():
    payload = {
        "name": "pkg",
        "files": [
            {
                "filename": "pkg-1.0-py3-none-any.whl",
                "url": "u1",
                "hashes": {"sha256": "a"},
                "upload-time": "2024-01-01T00:00:00Z",
                "yanked": False,
            },
            {
                "filename": "pkg-1.0.tar.gz",
                "url": "u2",
                "hashes": {"sha256": "b"},
                "upload-time": "2024-01-01T00:01:00Z",
                "yanked": False,
            },
            {
                "filename": "pkg-1.1.tar.gz",
                "url": "u3",
                "hashes": {},
                "upload-time": "2024-02-01T00:00:00Z",
                "yanked": "broken",
            },
            {"filename": "other-9.9.tar.gz", "url": "u4", "hashes": {}, "upload-time": None, "yanked": False},
        ],
    }
    releases = parse_simple_index(payload)
    assert [str(r.version) for r in releases] == ["1.0", "1.1"]
    assert releases[0].files[0].pure_python is True
    assert releases[1].yanked is True


def test_same_version_pins_reads_unconditional_exact_pins(tmp_path):
    info = tmp_path / "w-2.0.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: w\nVersion: 2.0.0\n"
        "Requires-Dist: w-cli (==2.0.0)\n"  # pinecone 2.2.2-5.0.1 still wrote the parentheses
        "Requires-Dist: W_Slim[server]==2.0\n"
        "Requires-Dist: w-tasks==2.0.0; extra == 'tasks'\n"
        "Requires-Dist: w-win==2.0.0; sys_platform == 'win32'\n"
        "Requires-Dist: w-ai==1.5.0\n"
        "Requires-Dist: w-star==2.0.*\n"
        "Requires-Dist: rich>=13\n"
    )
    assert same_version_pins(tmp_path, "2.0.0") == ["w-cli", "w-slim"]
    assert same_version_pins(tmp_path / "w-2.0.0.dist-info", "2.0.0") == []  # no metadata there
    # DT-DATA-63: dspy 0.1.5 pins dspy-ai at another version, 2.4.5.
    assert exact_pins(tmp_path) == [("w-cli", "2.0.0"), ("w-slim", "2.0"), ("w-ai", "1.5.0")]


def test_requires_dist_keeps_every_requirement_normalized(tmp_path, monkeypatch):
    # DT-DATA-14: extras and markers stay, since an integration behind an extra is still code the package calls.
    info = tmp_path / "w-2.0.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: w\nVersion: 2.0.0\n"
        "Requires-Dist: httpx (<1,>=0.23.0)\n"
        "Requires-Dist: numpy ; extra == 'datalib'\n"
        "Requires-Dist: not a requirement!!\n"
        "Requires-Dist: httpx (<1,>=0.23.0)\n"
        "Requires-Dist: W_Slim[server]==2.0\n"
    )
    wheel = "w-2.0.0-py3-none-any.whl"
    assert requires_dist(tmp_path, wheel) == [
        "httpx<1,>=0.23.0",
        'numpy; extra == "datalib"',
        "W_Slim[server]==2.0",
    ]
    monkeypatch.setattr("deptime.ingest.pypi.MAX_REQUIRES", 2)  # metadata is untrusted
    assert len(requires_dist(tmp_path, wheel)) == 2
    assert requires_dist(info, wheel) is None  # no metadata there

    bare = tmp_path / "bare" / "e-1.0.dist-info"
    bare.mkdir(parents=True)
    (bare / "METADATA").write_text("Metadata-Version: 2.1\nName: e\nVersion: 1.0\n")
    assert requires_dist(bare.parent, "e-1.0-py3-none-any.whl") == []  # a wheel's metadata is complete

    # An sdist's PKG-INFO, above a src/ layout too. One that lists nothing doesn't show there is nothing:
    # older setuptools left requirements to egg-info/requires.txt.
    top = tmp_path / "s-1.0"
    (top / "src").mkdir(parents=True)
    (top / "PKG-INFO").write_text(
        "Metadata-Version: 2.1\nName: s\nVersion: 1.0\nRequires-Dist: pydantic>=1\n"
    )
    assert requires_dist(top, "s-1.0.tar.gz") == requires_dist(top / "src", "s-1.0.tar.gz") == ["pydantic>=1"]
    (top / "PKG-INFO").write_text("Metadata-Version: 2.1\nName: s\nVersion: 1.0\n")
    assert requires_dist(top, "s-1.0.tar.gz") is None
    assert requires_dist(tmp_path, "w-2.0.0.tar.gz") is None  # no PKG-INFO


def test_project_urls_keeps_web_links_only(tmp_path, monkeypatch):
    # DT-CORE-29: metadata is untrusted, and the changelog link comes from here.
    info = tmp_path / "w-2.0.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: w\nVersion: 2.0.0\n"
        "Project-URL: Homepage, https://example.org\n"
        "Project-URL: Changelog,  https://example.org/changes \n"
        "Project-URL: Changelog, https://example.org/second\n"
        "Project-URL: Script, javascript:alert(1)\n"
        "Project-URL: Spaced, https://example.org/a b\n"
        "Project-URL: no url here\n"
    )
    wheel = "w-2.0.0-py3-none-any.whl"
    assert project_urls(tmp_path, wheel) == {
        "Homepage": "https://example.org",
        "Changelog": "https://example.org/changes",
    }
    monkeypatch.setattr("deptime.ingest.pypi.MAX_PROJECT_URLS", 1)
    assert project_urls(tmp_path, wheel) == {"Homepage": "https://example.org"}
    assert project_urls(info, wheel) is None  # no metadata there


def test_coverage_file_sets_name_makers(tmp_path):
    # DT-DATA-103: the metaclasses whose names the package's stub files list.
    cov = tmp_path / "coverage.toml"
    cov.write_text(
        '[[package]]\nname = "evt"\nname_makers = ["evt.meta.Meta"]\n\n[[package]]\nname = "other"\n'
    )
    assert load_coverage(cov).get("evt").name_makers == ("evt.meta.Meta",)
    assert load_coverage(cov).get("other").name_makers == ()
    assert load_coverage().get("gradio").name_makers == (
        "gradio.component_meta.ComponentMeta",
        "gradio.blocks_events.BlocksMeta",
    )
