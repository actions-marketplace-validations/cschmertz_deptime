# 03 — Product spec: DepTime v1

## Summary

> When a coding agent hits an `ImportError`, `AttributeError` or "unexpected keyword argument" in a fast-moving Python library, DepTime tells it in one call **what changed, in which release, and what to use instead**. Answers are computed from static diffs of every indexed release, not from docs or model memory.

DepTime is **free and open source (MIT)** and **runs locally** (`uvx deptime mcp`): code and errors never leave the machine ([ADR 0007](adr/0007-open-source-local-first.md)).

## Problem

- Models produce plausible-but-wrong library calls. Reported API-usage plausibility is under 30% across popular Python libraries, and deprecated usage reaches 70–90% when the surrounding code is already outdated ([The Deprecated API Trap](https://tianpan.co/blog/2026-04-17-deprecated-api-trap-ai-coding-agents)).
- The churn is real and recent:
  - LangChain 0.x → 1.0
  - `google-generativeai` → `google-genai`
  - pydantic v1 → v2
  - `openai` 0.x → 1.x
  - `mcp` 1.x → 2.x (`FastMCP` renamed `MCPServer`; verified on `mcp==2.3.0`)
- Today an agent's loop is: error → web search or changelog reading (thousands of tokens) → a guess → retry. The installed environment only shows the *current* API. It can't say when something was removed, what replaced it, or which pin restores it.

## Users and jobs

| Who | Job | Tool |
|---|---|---|
| Coding agents (Claude Code, Codex, Cursor, Copilot agent) mid-task | "This import/call just failed. Why, and what's the fix?" | `explain_error` |
| Coding agents writing new code from memory | "Does this API (and these kwargs) exist in the version installed here?" | `check_symbols`, `symbol_history` |
| Upgrade bots (Dependabot/Renovate PR fixers) | "What breaks for *my* usage between v1 and v2?" | `check_upgrade`, `deptime check-upgrade`, the GitHub Action; `diff_versions` with `used_symbols` |
| Humans (secondary) | The same questions, from a terminal or curl | `deptime` CLI, `/v1/*` |

## How it runs

| Mode | Command | For |
|---|---|---|
| **Local (default)** | `uvx deptime mcp` (stdio) | Claude Code, Cursor, Codex, VS Code, Claude Desktop: private and free |
| CLI | `deptime explain / history / check / diff` | Humans, scripts |
| Hosted (optional) | `deptime serve`: `/mcp` + `/v1/*` | Web clients that need a URL; demos ([05](05-self-hosting.md)) |

## Why DepTime vs. what exists

| Alternative | What it gives | What it lacks that DepTime adds |
|---|---|---|
| Introspecting the installed env (`dir()`, pyright) | The current version only | No history, no "renamed to", no pin |
| Context7 / Ref (versioned docs) | Docs prose for a version | No symbol-level boundaries, token-heavy, docs lag the code |
| [since-cutoff](https://github.com/MohammadHijjawi97/since-cutoff) | Local griffe diff of your pins vs. the model cutoff | Runs per project on demand, has no traceback entry point, and names replacements only when deprecation text says so explicitly |
| dep-diff-mcp | Upgrade plans from release notes | Notes are incomplete; DepTime reads the code |
| Web search | Anything | Slow, expensive, unverified |

## Tool contract (v1)

All tools are read-only and idempotent, and return structured output (pydantic models in `src/deptime/models.py`). **Field names are a public contract: add fields, don't rename them.** What 1.x promises about the contract is in the versioning section of [CHANGELOG.md](../CHANGELOG.md#versioning).

### `explain_error(traceback, installed_versions?, pip_freeze?) → ExplainResult` (main tool)

- **Input:**
  - `traceback`: the full traceback, or just the final exception line. Max 20,000 chars. A traceback flattened onto one line, an exception class in the middle of a line (a test runner's summary) and a library's own message quoted without its class (numpy 2's "`np.X` was removed in the NumPy 2.0 release") also work (DT-CORE-52).
  - Versions: `installed_versions` as a dict, or `pip_freeze` as `pip freeze`/`pip list` text.
  - The Python version, for a missing standard-library module or name: `"python"` in `installed_versions`, else the version the traceback's paths name (`lib/python3.12/`, and the file an `ImportError` names, `(/usr/lib/python3.10/collections/__init__.py)`), reported as `signal.python_version`.
  - A covered package listed under another distribution that installs the same code (`pinecone-client` 3.2.2 is pinecone 3.2.2) counts as that package. When another distribution installs other code under a covered import name (`agents`: TensorFlow Agents, ai-agents), the versions decide which one raised: a rival installed instead of the covered package, or a whole `pip_freeze` without it, puts the error in `not_covered` (DT-CORE-03).
- **Signal kinds it handles:**
  - `import_name` (`cannot import name 'X' from 'm'`)
  - `module_missing`: when the failing import line asks for a module under the one the error names (`from anthropic.types.beta.tools import ...` failing with "No module named 'anthropic.types.beta'") and the index has that module gone, or not there yet, the finding is about it, with a sentence on the package the error names; not when its versions are the package's and the package never comes back without it (DT-CORE-51). An IPython frame's code is the line its arrow marks (`---> 15 from x import y`).
  - `module_attribute`
  - `object_attribute` and `class_attribute` (resolved by class-name suffix)
  - `unexpected_kwarg`
  - `missing_argument`
  - `too_many_positional` ("takes 1 positional argument but 2 were given", DT-CORE-09): the last indexed release whose signature still took that many by position, and the first parameter it took by position that the installed one doesn't. One that became keyword-only reads `param_kind_changed`, with a `fix` of kind `keyword` (pass it by name, from the signatures); one that's gone reads `param_removed`. Only when the installed signature takes exactly the count the message gives (a method's count includes its instance).
  - `circular_import` is recognized and declined.
- An otherwise unclassified error has a finding when its innermost frame and full exception match a callable
  that the installed indexed release records as only raising. It returns `now_raises`, the indexed exception as
  untrusted text in `raises`, and the release where that behaviour began in `raises_since`, when known.
- **Errors raised inside a library:** when library A calls library B with an argument B no longer takes, Python raises at A's call site, so B isn't among the frames (openai calling `httpx.Client(proxies=...)`). When the frames' packages show no change, the other indexed packages with that name are searched. First come those that the package whose code raised lists in its `Requires-Dist` at the installed release, then the rest, with installed packages first in each group. Only concrete changes count, and the search stops at the first group that has one. The note names the calling package and says whether it lists the changed one in its requirements.
- **Output:** `findings[]`, best first. Each finding carries:
  - `defined_at` (DT-CORE-55): where the object `symbol` names is defined, when that's another path, in the same form: selenium's `webdriver.Chrome.__init__(chrome_options)` is `selenium.webdriver.chrome.webdriver.WebDriver.__init__(chrome_options)`, httpx's `Client` is `httpx._client.Client`. Read from the index on the side of the change that has the object (a removed one where it was last, one not yet added where it first is). Code goes against `symbol`; `defined_at` is the path the library's source and its tracebacks use.
  - `issue`: `symbol_removed`, `param_removed`, `never_existed`, `symbol_not_yet_added`, `param_not_yet_added`, `param_now_required`, `param_kind_changed`, `module_removed`, `now_raises`, or `present_in_installed_version`
  - `last_version_with` and `first_version_without` for a removal; `last_version_without` and `first_version_with` for a `*_not_yet_added` finding
  - `deprecated_in` and `deprecation_message`. A `@deprecated(...)` decorator's arguments are read, not quoted: langchain's `@deprecated("0.1.0", alternative="invoke", removal="0.2.0")` on `Chain.run` reads "run was deprecated in 0.1.0 and will be removed in 0.2.0. Use `invoke` instead." A pending deprecation (`pending=True`, or `PendingDeprecationWarning` as the category) isn't reported as one. An argument a function passes on under its own name, or through `**kwargs` it passes on whole, to a function of its package that deprecates it is deprecated too, up to three calls down: `httpx.Client(cert=...)` warns in `create_ssl_context`, `fastapi.Query(regex=...)` in the base class of `params.Query`. Only a warning that deprecates the argument itself counts ("`regex` has been deprecated"), not one about some of its values ("Using dict as a `filter` is deprecated"), and not one whose condition tests another argument the caller doesn't pass on. A warning kept in a module constant is read (pytest's `KEYWORD_MSG_ARG.format(func="skip")`).
  - `replacements[]`, each with `confidence`, `source` and `evidence`. Sources: the library's deprecation text (`deprecation_message`), a removal paired with an addition in the same release (`moved_heuristic`), quotes from the projects' migration guides and changelogs (`curated`, confidence 0.9; ADR 0006 lists the checks each passes), or the error text itself (`error_message`), as in numpy 2's "Use `np.nan` instead". A module-level name removed while another module-level path still has its object points there (`moved_heuristic`, confidence 0.75; 0.6 when that path now holds a copy, as `pydantic.v1` does in pydantic 2.0), unless it already has a hint at 0.75 or more: numpy 2.0's `numpy.lib.arraysetops.union1d` gives `numpy.union1d`. Of several such paths, the one in a module that holds the definition, then the shortest. A parameter removed from a function in the same release that adds one whose name differs only in case or underscores is a rename (`moved_heuristic`, confidence 0.8), as in mcp 2.0's `ServerSession.elicit(requestedSchema)` → `requested_schema`; not when the new name is private or either one can't be passed by keyword. A target named by the error text is kept only if the index has it: a public path of the package at the installed release or the first release without the old name, a parameter of the same function, or the name in the covered package the message says it moved to. A target in deprecation text is looked up in the package's index as of the release that deprecates the name, and given as the public path it means (numpy's "Please use `prod` instead" on `numpy.product` gives `numpy.prod`). A name written with a leading dot or through an instance is a member of the same class (pandas' "Use .items instead" on `DataFrame.iteritems` gives `pandas.DataFrame.items`), and a Python keyword or a word of prose (numpy's "its use is discouraged") is never a target. One the index contradicts (a path in the package's own namespace that it doesn't have, or a bare name that appears nowhere in the package and isn't a builtin or a standard-library module) stays listed at confidence 0.5, so it is never stated as advice. A member of an object the package binds as an attribute, such as matplotlib's `matplotlib.colormaps.register`, can't be checked, so it isn't contradicted. Names outside the package, such as another distribution's or the standard library's, keep their score.
  - `fix` (DT-CORE-29): the one change the index proves, as data, never written text: `kind` (`path` or `argument`), `old`, `new`, `verified_at`, `same_object`, and the replacement's `confidence`, `source` and `evidence`. A replacement qualifies at confidence 0.75 or more, or when its target is the very object the old path was, and only if the index shows the target at the installed release (else the newest): a path there (a module for a module, a name for a name), or an argument the callable accepts there. `same_object` is true when nothing else needs to change: the same definition at another path, or a parameter renamed with only its case or underscores changed. Otherwise it's another object or parameter the library or a curated guide names instead (`pandas.DataFrame.append` → `pandas.concat`, selenium's `executable_path` → `service`), whose arguments or value may differ; a path fix then carries the new callable's `signature`. The same object wins; otherwise exactly one target must qualify, so httpx's "Use 'proxy' or 'mounts' instead" gives no fix. A target outside the index, such as the standard library's `urllib.parse.quote`, can't be checked, so it gives none either.
  - `signature_before` and `signature_after`: a callable's parameters (a class's `__init__`) at the release before the change (`last_version_with`, or `last_version_without` for `*_not_yet_added`) and after it (`first_version_without` or `first_version_with`, else the installed release)
  - `links`: the PyPI pages of the releases on each side, then the changelog or release notes the project's `Project-URL` metadata names for the later one (labels such as `Changelog`, `Changes`, `Release notes`, `What's new`), recorded at ingest; a `Project-URL` that isn't an `http(s)` address is dropped
  - `pin_to_restore`
  - `confidence`
  - `explanation`
  - `internal`: true when the name isn't public API but a module binds it: a private name such as pymongo 4.8's `pymongo.cursor._QUERY_OPTIONS`, a name a module imports for its own use such as instructor's `core.patch.handle_response_model`, a name in a private module, or a class's private member or a private class's member, such as weaviate's `_Collections._get_all` (DT-DATA-46). Their history is indexed too (DT-DATA-22), so a removed one is `symbol_removed` with its versions, not `never_existed`. A removed import points to what it imported: at 0.75 when that is in the package and still there, at 0.6 when it is another distribution's (sqlmodel's `AsyncConnection` is sqlalchemy's). Otherwise, when exactly one other module defines the same name in the release that drops it, that path at 0.6 (pymongo 4.9's `pymongo.cursor_shared._QUERY_OPTIONS`). Private members of classes and the members of private classes aren't indexed, so a missing one is `never_existed` at `low` confidence, and the explanation says DepTime can't tell.
- Real output, from the actual httpx 0.27.2/0.28.1 wheels:

```json
{
  "package": "httpx",
  "symbol": "httpx.Client.__init__(proxies)",
  "issue": "param_removed",
  "installed_version": "0.28.1",
  "last_version_with": "0.27.2",
  "first_version_without": "0.28.1",
  "deprecated_in": "<=0.27.2",
  "deprecation_message": "The 'proxies' argument is now deprecated. Use 'proxy' or 'mounts' instead.",
  "replacements": [{"target": "proxy", "confidence": 0.8, "source": "deprecation_message"}, {"target": "mounts", "confidence": 0.79, "source": "deprecation_message"}],
  "pin_to_restore": "httpx<=0.27.2",
  "confidence": "high"
}
```

### `symbol_history(package, path) → SymbolHistory`

- Reports first and last indexed release, `present_in_latest`, the signature at the last release where the symbol was seen, events (added, removed, deprecated, param changes, moved), and replacements.
- `ever_seen: false` means no indexed release ever exposed that path. This is the "you probably hallucinated this" signal.

### `check_symbols(package, version, symbols[{path, kwargs[]}]) → CheckSymbolsResult`

- A batch pre-flight check before writing code. Each symbol gets `present`, `missing` or `not_indexed`, plus `rejected_kwargs` and a deprecation note. A keyword the signature doesn't name but takes through its `**kwargs` catch-all goes in `unchecked_kwargs`, with a sentence in `hint`: the library decides at run time whether to accept it, so DepTime can't tell (DT-CORE-94: SQLAlchemy 2.0's `create_engine(url, **kwargs)` refuses `encoding` with its own TypeError, #89). When an earlier release deprecated that keyword through its `**kwargs` and this one doesn't, `hint` also says it is no longer warned about, with the last release that warned and its warning (DT-CORE-95: `Table(autoload=)`, last deprecated in SQLAlchemy 1.4.54). A keyword the release deprecates through it is a deprecation instead. A keyword a decorator takes and drops with a warning isn't rejected but deprecated, where a `coverage.toml` `dropped_kwargs` rule names it (DT-DATA-106: from 1.0, huggingface_hub's `@validate_hf_hub_args` drops `proxies` from `hf_hub_download(...)`, so the call runs). A class's deprecation note is its own, else its own `__init__`'s when the text names the class and isn't about one of its arguments, a way of passing something, or the constructor alone ("Repository is deprecated" on huggingface_hub 0.20's `Repository.__init__`; not an `__init__` it inherits, DT-CORE-53). Given how many arguments a call passes by position (`positional`), `missing_args` lists the required parameters it passes neither way (DT-CORE-34), and `max_positional` is set when it passes more by position than the signature takes, with the last release that took them in `hint` (DT-CORE-50). `unknown` (DT-CORE-32) means the index can't tell, and `hint` says why: the path goes through an object that isn't a module or class (`pytest.mark` is an instance, whose attributes are any mark's name), or into a distribution DepTime doesn't index. A path through an alias into another covered package (`fastapi.status` is `starlette.status`) is checked in that package, at the newest indexed release the package's requirement allows. A name a class inherits from a standard-library base (`enum.Enum`, `unittest.TestCase`) is asked of that base directly; one that only some Python versions have is `unknown`, with those versions in `hint` (`unittest.TestCase.assertStartsWith`, 3.14 and later), and so is any name under a base class one of the Pythons DepTime runs on lacks (`asyncio.AbstractChildWatcher`, gone in 3.14). The answer doesn't depend on the Python running DepTime (DT-CORE-92; `src/deptime/stdlib_members.txt`, built by `tools/stdlib_members.py` from typeshed's stubs and CPython 3.9 to 3.15). A name a class lacks is also `unknown` when the class takes names from somewhere in its own package that can't be read without running it (DT-DATA-103): a base class that is a call's result (django's `Manager(BaseManager.from_queryset(QuerySet))`) or a name served at runtime, a class whose bases can't be put in order, or a metaclass `coverage.toml` names (`name_makers`) that makes names when a class is created, in a release with no stub file that lists them (gradio 6.20 to 6.26, whose components' event methods are made from each class's `EVENTS`).
- `code` (DT-CORE-07) checks a snippet instead of, or as well as, `symbols`: read with `ast`, never run, it gives the package's modules and names the code imports, the attribute chains it reads off them, the keyword arguments of each call to one, and the attributes it reads off an object it builds by calling one (`client = httpx.Client()` then `client.get(...)`), only where the index shows that call builds a class. The note says how many names it read.
- If `version` isn't indexed, the answer uses the nearest earlier indexed release and says so in the response.

### `diff_versions(package, from_version, to_version?, used_symbols?, include_added?, limit?) → DiffResult`

- Events in `(from, to]`, most severe first.
- `from_version` can be a date (`YYYY-MM-DD`), which covers "everything since my training cutoff."
- `used_symbols` filters the results to your own usage: changes on those paths and below, a class member's at the path given (not at the class that defines it), and a parent module or class removed, moved or retyped in the range (or added there, for code written against `to`), with the used paths it takes in `affects` (DT-CORE-33). A used class whose own `__init__` becomes deprecated, as `check_symbols` reads it, gets a `deprecated` event of its own with `detail.via` `__init__`, unless the class said the same in the release before (DT-CORE-53); `symbol_history` lists it too.
- A used path that no indexed release has, so no event can name it, is listed in `never_seen` when `check_symbols` reads it `missing` at one end of the range or both, with those ends in `missing_in`, and `note` says so (DT-CORE-54): langgraph 0.0.37's own `checkpoint.memory` has no `InMemorySaver`, which 0.3's comes from langgraph-checkpoint (`unknown` there). Not one a listed event's `affects` already takes; a project's suppression of the path, or of `never_existed`, leaves it out.

### `check_upgrade(package, from_version, to_version?, code?, files?) → UpgradeCheckResult`

- What updating one package breaks in the code given (DT-CORE-68): `deptime check-upgrade`'s check as one call, for an agent or a client with no shell. `code` is one snippet, reported at file `<code>`; `files` maps relative paths to sources. Up to 2,000,000 characters are read across both; files past that are left out and `note` says so. No filesystem path is taken: the hosted server would read its own disk.
- Each use is checked with `check_symbols` at `to_version` (default: the newest indexed release) and at `from_version`. A break (`breaks`) is flagged at `to` and not at `from`: a name missing, a keyword not accepted, a required argument not passed, more arguments by position than it takes, or a call to a callable that only raises, with its locations and explain_error's finding (the release that changed it, the replacements, a `fix` where the index proves one). Deprecations at `to`, uses the index can't tell about (`unknown`; one for each keyword in a use's `unchecked_kwargs`, with `kwarg` set and the lines that pass it, DT-CORE-94, and the last release that warned about it when none does any more, DT-CORE-95) and uses flagged at both ends (`failing_before`) are `notices`, never breaks.
- A package DepTime doesn't index comes back in `not_covered`. The local server applies the project's suppressions, as `deptime check-upgrade` does.
- An update the index can't compare comes back in `not_indexed`, with the reason in its `note`, never as "no break" (DT-CORE-79): `to_version` newer than the newest indexed release, or older than the earliest, when the nearest indexed release is `from_version`'s own. From an older release, the check goes as far as the newest indexed one and sets `newer_than_index`. A version that isn't one (`>=0.27`) is in `skipped` (DT-CORE-80).

### `coverage() → CoverageResult` (never rate-limited)

- Lists the indexed packages and version ranges, the version policy, and packages that are configured but not indexed yet.

## Answer semantics (guarantees)

1. **Deterministic, no LLM at serve time** ([ADR 0006](adr/0006-no-llm-at-serve-time.md)). The same index and the same input always give the same answer.
2. **Evidence on every claim.** Version boundaries come from the indexed releases. Replacements carry their source text.
3. **Confidence:**
   - `high`: the installed version is indexed exactly.
   - `medium`: answered from the nearest indexed release, or from the window between two indexed releases.
   - `low`: no installed version was given.
   - Each finding lists the facts behind it in `confidence_factors` (DT-CORE-30): `installed_version_indexed`, `_between_releases`, `_after_newest`, `_before_first` or `_unknown` (for the standard library, `python_version_given`, `_from_traceback` or `_unknown`); `module_static`, `module_has_getattr` (the name's module defines a `__getattr__` that can create names at runtime) or `served_by_getattr` (the name is one it serves); `public_name` or `internal_name`; and for the first replacement, `replacement_from_library`, `replacement_inferred`, `replacement_curated` or `replacement_from_error`.
   - `explain_error(min_confidence=...)` leaves out findings below that level and counts them in `below_min_confidence`.
7. **Suppressions are the project's, and counted.** A project lists changes that don't matter to it in `deptime.toml` (`[[suppress]]`), or `[[tool.deptime.suppress]]` in `pyproject.toml`, each with a `package` and optionally a `path` (it and everything under it), a `kind` (a finding's `issue` or an event's `kind`) and a `reason`. The local server reads them from the directory it runs in (or `DEPTIME_PROJECT_DIR`); hosted mode never does. `explain_error`, `diff_versions` and `symbol_history` leave matching findings and events out, count them in `suppressed`, and say so in `note`; `check_symbols` isn't affected.
4. **Honest boundaries.**
   - `first_version_without` is the *first indexed* release without the symbol; unindexed releases may sit in between.
   - `pin_to_restore` therefore uses `<=last_version_with`, which is always correct, rather than `<first_version_without`.
   - Likewise `first_version_with` is the *first indexed* release with the symbol or parameter, and `last_version_without` the last indexed one shown without it, so an addition reads "appears between X and Y", never "added in Y". A `*_not_yet_added` finding pins `>=first_version_with`.
   - `deprecated_in = "<=X"` when the deprecation already existed in the earliest indexed release X.
5. **Say "don't know" instead of guessing.** A package outside coverage goes into `not_covered`. Unsupported error shapes return a `note`, not a guess.
6. **Mined text is untrusted data.** Deprecation messages come from third-party source code: they're length-capped and must be quoted, never followed ([08-privacy-and-security.md](08-privacy-and-security.md)). The traceback passed to `explain_error` is untrusted too: a replacement it names counts only once the index confirms it.

## Coverage v1

- **Policy** (`src/deptime/coverage.toml`): for every minor series active since 2023-01-01, index every release, so a patch-level break gets its exact boundary (DT-DATA-19). No pre-releases and no yanked releases.
- **Tier A (AI and agent stack, 28 packages):** openai, anthropic, google-genai, google-generativeai, mistralai, litellm, langchain (+core, community, openai), langgraph, llama-index-core, mcp, fastmcp, pydantic (+settings), pydantic-ai-slim, openai-agents, crewai, dspy, instructor, transformers (stored with its classes' own members, DT-DATA-16), huggingface-hub, chromadb, qdrant-client, pinecone, weaviate-client, ollama.
- **Tier B (libraries with documented breaking changes, 32 packages):** fastapi, starlette, uvicorn, gunicorn, httpx, sqlalchemy, sqlmodel, pandas, numpy (via its stubs), pillow, pypdf, polars, scikit-learn, matplotlib, streamlit, gradio, django, flask, werkzeug, celery, redis, pymongo, selenium, urllib3, cryptography (its Rust core via its stubs, names only), oauthlib, aiohttp, pytest, typer, click, marshmallow, python-dateutil.
- **Standard library:** module availability per Python version, from typeshed `stdlib/VERSIONS` (DT-DATA-06; `src/deptime/stdlib_versions.txt`, read at query time). This catches removals like `distutils`, `imp` and `cgi`, and modules newer than the Python in use (`tomllib`). A finding about one has `package` `python`. The names inside standard modules whose presence changes between Python 3.9 and 3.15 come from typeshed's stubs, read statically (DT-DATA-47; `src/deptime/stdlib_names.txt`, built by `tools/stdlib_names.py`): `collections.Mapping` (gone in 3.10, the same object as `collections.abc.Mapping`), `asyncio.coroutine` (3.11), `configparser.SafeConfigParser`, `ssl.wrap_socket` and `pkgutil.ImpImporter` (3.12), and names added later, such as `typing.Self` (3.11). typeshed doesn't model 3.8 and earlier, so names removed by then aren't known, and `explain_error` doesn't track class members (`unittest.TestCase.assertEquals`) yet; `check_symbols` reads them from their own table (DT-CORE-92, under `check_symbols`). A name a CPython interpreter shows the stubs got wrong is left out (typeshed drops some deprecated names a module `__getattr__` still serves, such as `sqlite3.version` in 3.12); the 3.9, 3.11 and 3.15 boundaries weren't checked that way. What's New gives a replacement for some removals, kept as curated hints with `package = "python"` (DT-DATA-48): `imp` → `importlib`, `asyncore` → `asyncio`, `configparser.SafeConfigParser` → `configparser.ConfigParser`, `ssl.wrap_socket` → `ssl.SSLContext.wrap_socket`.
- **Skipped in v1:** boto3 (generated code), torch and tensorflow (compiled), apache-airflow (too large).

## Non-goals for v1

- npm or any other ecosystem.
- Docs, code examples or semantic search.
- Codemods or auto-fix PRs.
- CVE or license data.
- Dependency resolution.
- Private packages and teams.
- A CI app.
- LLM-written summaries.
- Type inference through arbitrary instance chains. v1 resolves `Class.attr` by class name.
- Compiled APIs without stubs. These are reported as not covered rather than guessed.
- Python older than 3.8.

## Quality bar (measured by `bench/`, DT-QA-*)

| Metric | Target |
|---|---|
| Correct root cause + version boundary on the traceback benchmark | ≥ 80% |
| Correct replacement, when one exists | ≥ 60% |
| False "removed" or "never_existed" rate in spike S1 sampling | ≤ 10% (S1's go/no-go bar) |
| Server p95 latency per tool call | < 150 ms |
| New PyPI release indexed (p95) | < 24 h |

## Open questions

- Should rename maps also be exposed as MCP *resources* for clients that prefetch context?
