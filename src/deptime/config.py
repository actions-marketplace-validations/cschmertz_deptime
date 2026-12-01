"""Runtime settings (from environment) and the coverage list (packaged `deptime/coverage.toml`)."""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from importlib import resources
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion

# Rolling GitHub Release that CI refreshes twice a day (.github/workflows/build-index.yml).
DEFAULT_INDEX_URL = "https://github.com/cschmertz/deptime/releases/download/index"


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _env_int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, "true" if default else "false").lower() in {"1", "true", "yes", "on"}


def default_home() -> Path:
    """Where DepTime keeps its index and build cache: $DEPTIME_HOME, else $XDG_CACHE_HOME/deptime, else ~/.cache/deptime."""
    explicit = os.environ.get("DEPTIME_HOME", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    return (Path(xdg).expanduser() if xdg else Path.home() / ".cache") / "deptime"


@dataclass(frozen=True)
class Settings:
    index_path: Path  # the SQLite index the tools read
    cache_dir: Path  # ingestion build cache: artifacts, extracted wheels, snapshots
    coverage_file: Path | None  # None = the coverage list packaged with deptime
    index_url: str  # base URL serving manifest.json + index.sqlite.xz (+ .gz for older clients)
    index_max_age_hours: int  # how stale a *downloaded* index may get before a refresh check
    offline: bool  # never touch the network (no index download/refresh)
    # --- hosted mode only (local stdio mode never meters) ---
    host: str
    port: int
    public_url: str
    trust_proxy_headers: bool
    anon_daily_limit: int
    key_monthly_limit: int
    dev_api_keys: str  # comma-separated keys for trusted callers
    # With trust_proxy_headers: proxies *append* to X-Forwarded-For, so the client is this many hops from the right.
    trusted_proxy_hops: int = 1
    client_ip_header: str = ""  # e.g. "Fly-Client-IP": a header your platform's proxy sets (wins over XFF)
    # Install a downloaded index only when its signed build provenance verifies, refreshes included (DT-OSS-09).
    verify_index: bool = False

    @classmethod
    def from_env(cls) -> Settings:
        home = default_home()
        coverage = os.environ.get("DEPTIME_COVERAGE_FILE", "").strip()
        return cls(
            index_path=Path(_env("DEPTIME_INDEX_PATH", str(home / "index.sqlite"))).expanduser(),
            cache_dir=Path(_env("DEPTIME_CACHE_DIR", str(home / "build"))).expanduser(),
            coverage_file=Path(coverage).expanduser() if coverage else None,
            index_url=_env("DEPTIME_INDEX_URL", DEFAULT_INDEX_URL).rstrip("/"),
            index_max_age_hours=_env_int("DEPTIME_INDEX_MAX_AGE_HOURS", 24),
            offline=_env_bool("DEPTIME_OFFLINE", False),
            host=_env("DEPTIME_HOST", "127.0.0.1"),
            port=_env_int("DEPTIME_PORT", 8000),
            public_url=_env("DEPTIME_PUBLIC_URL", "http://127.0.0.1:8000"),
            trust_proxy_headers=_env_bool("DEPTIME_TRUST_PROXY_HEADERS", False),
            anon_daily_limit=_env_int("DEPTIME_ANON_DAILY_LIMIT", 25),
            key_monthly_limit=_env_int("DEPTIME_KEY_MONTHLY_LIMIT", 20000),
            dev_api_keys=_env("DEPTIME_DEV_API_KEYS", ""),
            trusted_proxy_hops=max(1, _env_int("DEPTIME_TRUSTED_PROXY_HOPS", 1)),
            client_ip_header=_env("DEPTIME_CLIENT_IP_HEADER", ""),
            verify_index=_env_bool("DEPTIME_VERIFY_INDEX", False),
        )


@dataclass(frozen=True)
class VersionPolicy:
    since: date
    recent_months: int
    include_prereleases: bool
    include_yanked: bool
    whole_series: bool = False  # every release of an active series, not only its first and last (DT-DATA-19)

    def describe(self) -> str:
        since = self.since.isoformat()
        selection = (
            f"every release of every minor series active since {since}"
            if self.whole_series
            else f"first+last release of every minor series active since {since}, "
            f"plus every release from the last {self.recent_months} months"
        )
        return (
            f"{selection}; "
            f"pre-releases {'included' if self.include_prereleases else 'excluded'}, "
            f"yanked {'included' if self.include_yanked else 'excluded'}"
        )


@dataclass(frozen=True)
class ServedRule:
    """Names a package serves through its own import machinery rather than by binding them (DT-DATA-52), in each
    release whose `file` (a path in the analysed artifact) matches the regular expression `when`. One of:
    - `module`, importable as the module `serves` with every name that module binds, `{part}` matching one
      dotted part the same in both;
    - in each module `modules` matches, `<name><add>` as `<name>` for each name ending in `ending` that the
      module binds;
    - in each module `modules` matches, each key of the literal mapping `table` (`<file>:<NAME>`), and the key
      plus `add`, as the name `target` gives for the key's value matching `value` (DT-DATA-58): transformers 5
      serves `ElectraTokenizer` as `BertTokenizer`, `SLOW_TO_FAST_CONVERTERS` mapping it to `BertConverter`.
      That name is looked up in the module, then in the package's top-level module; failing both, another key
      with the same value is, in the table's order;
    - without `modules`, each key of the literal mapping `table`, an import path written `module:name`, as the
      path its value names (`module:name` or dotted), in a release that has the key's module, with `message` as
      its deprecation, `{key}` and `{value}` filled in as the table writes them (DT-DATA-60): pydantic 2 serves
      `pydantic.error_wrappers.ValidationError` as `pydantic.ValidationError`, from `MOVED_IN_V2` in
      `pydantic/_migration.py`, with a warning that it moved;
    - in each module `modules` matches, each public member of each class `members_of` names there, as a name of
      the module, `prefix` before it (`{class}` is the class's name): pillow binds `PIL.Image.LANCZOS` and
      `PIL.DdsImagePlugin.DDSD_CAPS` with `setattr(module, ..., item.value)` over its enums (DT-DATA-86).
    Assembly counts a served name as public only where some release has it as public API, except a
    `members_of` name: the module sets it on import, every time, so it is public API where it is served.
    """

    file: str
    when: str
    module: str = ""
    serves: str = ""
    modules: tuple[str, ...] = ()
    ending: str = ""
    add: str = ""
    table: str = ""
    value: str = ""
    target: str = ""
    message: str = ""
    members_of: tuple[str, ...] = ()
    prefix: str = ""

    def __post_init__(self) -> None:
        re.compile(self.when)
        if self.members_of or self.prefix:
            others = (self.module, self.serves, self.ending, self.add, self.table, self.value, self.target)
            if not (self.members_of and self.modules) or any(others) or self.message:
                raise ValueError(f"served rule with `members_of` needs `modules`, `prefix` at most: {self}")
            if not all(re.fullmatch(r"[A-Za-z_]\w*", c) for c in self.members_of):
                raise ValueError(f"served rule's `members_of` names classes in the module: {self}")
            if not re.fullmatch(r"(?:\w|\{class\})*", self.prefix):
                raise ValueError(f"served rule's `prefix` is a name's start, `{{class}}` allowed: {self}")
            return
        paths_table = bool(self.table) and not self.modules and not self.module
        if not paths_table and (
            bool(self.module) == bool(self.modules) or bool(self.module) != bool(self.serves)
        ):
            raise ValueError(f"served rule needs `module` and `serves`, `modules`, or a `table`: {self}")
        if self.module and _parts(self.module) != _parts(self.serves):
            raise ValueError(f"served rule's `module` and `serves` need the same {{parts}}: {self}")
        if self.message and (self.modules or not self.table):
            raise ValueError(
                f"served rule's `message` goes with a `table` of import paths, without `modules`: {self}"
            )
        if self.table and not self.modules:
            if self.module or self.ending or self.add or self.value or self.target:
                raise ValueError(f"served rule with a `table` of import paths takes no other names: {self}")
            if not re.fullmatch(r"[^:]+:[A-Za-z_]\w*", self.table):
                raise ValueError(f"served rule's `table` needs `<file>:<NAME>`: {self}")
        elif self.table:
            if self.ending or not re.fullmatch(r"[^:]+:[A-Za-z_]\w*", self.table):
                raise ValueError(
                    f"served rule with `table` needs `modules`, no `ending`, and `<file>:<NAME>`: {self}"
                )
            if not (self.value and self.target) or _parts(self.value) != _parts(self.target):
                raise ValueError(
                    f"served rule with `table` needs `value` and `target` with the same {{parts}}: {self}"
                )
        elif self.value or self.target:
            raise ValueError(f"served rule's `value` and `target` go with `table`: {self}")
        elif self.modules and not (self.ending and self.add):
            raise ValueError(f"served rule with `modules` needs `ending` and `add`: {self}")

    def as_dict(self) -> dict[str, object]:
        """As a snapshot records it (JSON: lists, not tuples)."""
        return {
            "file": self.file,
            "when": self.when,
            "module": self.module,
            "serves": self.serves,
            "modules": list(self.modules),
            "ending": self.ending,
            "add": self.add,
            "table": self.table,
            "value": self.value,
            "target": self.target,
            "message": self.message,
            # Only when set: a rule without them reads as before, so its package's snapshots stay current.
            **({"members_of": list(self.members_of), "prefix": self.prefix} if self.members_of else {}),
        }


def _parts(pattern: str) -> list[str]:
    return sorted(re.findall(r"\{(\w+)\}", pattern))


@dataclass(frozen=True)
class DroppedKwargsRule:
    """Keywords a decorator takes and drops with a warning before it calls the function it wraps (DT-DATA-106), so a
    call that passes one runs, though the function's signature doesn't name it: from 1.0, huggingface_hub's
    `@validate_hf_hub_args` pops `proxies`, `resume_download`, `force_filename` and `local_dir_use_symlinks`
    (`smoothly_deprecate_legacy_arguments`), so `hf_hub_download(repo, name, proxies=p)` still downloads.

    Each of `kwargs` holds in a release whose `file` matches `when` with `{kwarg}` as that keyword, on each function
    `functions` names (by qualified name, `HfApi.hf_hub_download`, the end of its definition's path) that the
    release decorates with `decorator`: the function deprecates it, with `message`, `{kwarg}` filled in. A keyword
    the signature names stays as it is."""

    decorator: str
    file: str
    when: str
    kwargs: tuple[str, ...]
    functions: tuple[str, ...]
    message: str

    def __post_init__(self) -> None:
        if "{kwarg}" not in self.when:
            raise ValueError(
                f"dropped_kwargs rule's `when` needs `{{kwarg}}`, the code that drops each one: {self}"
            )
        re.compile(self.when.replace("{kwarg}", "x"))
        if not (self.kwargs and self.functions and self.message):
            raise ValueError(f"dropped_kwargs rule needs `kwargs`, `functions` and a `message`: {self}")
        if not re.fullmatch(r"[A-Za-z_]\w*", self.decorator):
            raise ValueError(f"dropped_kwargs rule's `decorator` is the decorator's own name: {self}")
        if not all(re.fullmatch(r"[A-Za-z_]\w*", k) for k in self.kwargs):
            raise ValueError(f"dropped_kwargs rule's `kwargs` are argument names: {self}")
        if not all(re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", f) for f in self.functions):
            raise ValueError(f"dropped_kwargs rule's `functions` are qualified names: {self}")

    def as_dict(self) -> dict[str, object]:
        """As a snapshot records it (JSON: lists, not tuples)."""
        return {
            "decorator": self.decorator,
            "file": self.file,
            "when": self.when,
            "kwargs": list(self.kwargs),
            "functions": list(self.functions),
            "message": self.message,
        }


@dataclass(frozen=True)
class PackageSpec:
    name: str  # canonical PEP 503 name
    import_names: tuple[str, ...]
    tier: str
    notes: str = ""
    # Modules below which folders without `__init__.py` aren't loaded as packages (DT-DATA-23).
    namespace_skip: tuple[str, ...] = ()
    # Other distributions that install this code with the same version numbers, as requirements whose specifier
    # holds the versions that do: `pinecone-client<6` (DT-CORE-03).
    installed_as: tuple[Requirement, ...] = ()
    # Distributions that install other code under the same import name, canonical names (DT-CORE-03).
    shares_import_name_with: tuple[str, ...] = ()
    # Store each class's own members once, with its MRO, and resolve inherited members when queried (DT-DATA-16;
    # every package since DT-DATA-49).
    own_members: bool = True
    # Names the package serves through its import machinery (DT-DATA-52).
    served: tuple[ServedRule, ...] = ()
    # Private import roots the wheel also installs, recorded as internal names only, never public API (DT-DATA-62):
    # pytest's `_pytest`, whose modules plugins import. Tracebacks from them map to the package too.
    internal_names: tuple[str, ...] = ()
    # Modules whose callables are recorded without their parameters (DT-DATA-88): hand-written stubs for compiled
    # code, whose argument names can differ from the code's. cryptography 43's stub names `AESGCM.generate_key`'s
    # argument `key_size`; the Rust takes `bit_length`.
    no_params: tuple[str, ...] = ()
    # Metaclasses that make names when a class is created, which the package's own stub files list (DT-DATA-103):
    # gradio's `ComponentMeta` binds each event in a component's `EVENTS` as a method. In a release with no stub
    # file beside the metaclass or a class it makes, a name such a class lacks is unknown, not missing.
    name_makers: tuple[str, ...] = ()
    # Keywords a decorator takes and drops with a warning, though the function it wraps doesn't name them
    # (DT-DATA-106): huggingface_hub 1.0's `@validate_hf_hub_args` drops `proxies` from `hf_hub_download(...)`.
    dropped_kwargs: tuple[DroppedKwargsRule, ...] = ()

    def alias_version(self, installed: dict[str, str]) -> tuple[str, str] | None:
        """(distribution, version) of the first `installed_as` entry that `installed` lists in its range."""
        for req in self.installed_as:
            other = canonicalize_name(req.name)
            version = installed.get(other)
            try:
                if version and req.specifier.contains(version, prereleases=True):
                    return other, version
            except InvalidVersion:
                continue
        return None


@dataclass(frozen=True)
class Coverage:
    policy: VersionPolicy
    packages: tuple[PackageSpec, ...]

    def get(self, name: str) -> PackageSpec | None:
        wanted = canonicalize_name(name)
        return next((p for p in self.packages if p.name == wanted), None)

    def with_indexed(self, indexed: Iterable[tuple[str, Sequence[str], str]]) -> Coverage:
        """This list, plus a bare entry for each `(name, import names, tier)` it doesn't have (DT-CORE-93).

        The index is rebuilt twice a day and deptime only when it is released, so an index can hold a package this
        deptime's list doesn't. Its row says what answering needs: pillow imports as `PIL`, not `pillow`."""
        extra = tuple(
            PackageSpec(name=name, import_names=tuple(import_names), tier=tier)
            for name, import_names, tier in indexed
            if import_names and self.get(name) is None
        )
        return replace(self, packages=self.packages + extra) if extra else self

    def installed_under(self, name: str) -> PackageSpec | None:
        """The covered package whose code `name` installs under another distribution name (`installed_as`)."""
        wanted = canonicalize_name(name)
        return next(
            (p for p in self.packages if any(canonicalize_name(r.name) == wanted for r in p.installed_as)),
            None,
        )

    def packages_for_module(self, module: str) -> list[PackageSpec]:
        """Packages whose import names are the longest dotted prefix of `module`.

        `google.genai.types` -> google-genai; `agents.run` -> openai-agents. Several packages can tie
        (import-name collisions); callers disambiguate with installed_versions.
        """
        best_len, best = 0, []
        for spec in self.packages:
            for import_name in (*spec.import_names, *spec.internal_names):
                if module == import_name or module.startswith(import_name + "."):
                    n = import_name.count(".") + 1
                    if n > best_len:
                        best_len, best = n, [spec]
                    elif n == best_len and spec not in best:
                        best.append(spec)
        return best


def load_coverage(path: Path | None = None) -> Coverage:
    """Load a coverage file, or the list packaged with deptime when `path` is None."""
    text = (
        path.read_text(encoding="utf-8")
        if path is not None
        else resources.files("deptime").joinpath("coverage.toml").read_text(encoding="utf-8")
    )
    raw = tomllib.loads(text)
    pol = raw.get("policy", {})
    policy = VersionPolicy(
        since=date.fromisoformat(pol.get("since", "2023-01-01")),
        recent_months=int(pol.get("recent_months", 12)),
        include_prereleases=bool(pol.get("include_prereleases", False)),
        include_yanked=bool(pol.get("include_yanked", False)),
        whole_series=bool(pol.get("whole_series", False)),
    )
    packages = tuple(
        PackageSpec(
            name=canonicalize_name(p["name"]),
            import_names=tuple(p.get("import_names") or [canonicalize_name(p["name"]).replace("-", "_")]),
            tier=p.get("tier", "B"),
            notes=p.get("notes", ""),
            namespace_skip=tuple(p.get("namespace_skip", ())),
            installed_as=tuple(Requirement(r) for r in p.get("installed_as", ())),
            shares_import_name_with=tuple(canonicalize_name(n) for n in p.get("shares_import_name_with", ())),
            own_members=bool(p.get("own_members", True)),
            served=tuple(
                ServedRule(**{k: tuple(v) if k in ("modules", "members_of") else v for k, v in r.items()})
                for r in p.get("served", ())
            ),
            internal_names=tuple(p.get("internal_names", ())),
            no_params=tuple(p.get("no_params", ())),
            name_makers=tuple(p.get("name_makers", ())),
            dropped_kwargs=tuple(
                DroppedKwargsRule(
                    **{k: tuple(v) if k in ("kwargs", "functions") else v for k, v in r.items()}
                )
                for r in p.get("dropped_kwargs", ())
            ),
        )
        for p in raw.get("package", [])
    )
    return Coverage(policy=policy, packages=packages)
