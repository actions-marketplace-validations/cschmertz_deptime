<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/deptime-wordmark-dark.svg">
    <img alt="DepTime" src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/deptime-wordmark-light.svg" width="340">
  </picture>
</h1>

<h3 align="center">Find what breaks. Know what replaces it.</h3>

<p align="center">Every line of Python code a dependency update breaks, the release that changed it, and what to use instead.<br>No AI model in the loop.</p>

<div align="center">

[![PyPI](https://img.shields.io/pypi/v/deptime)](https://pypi.org/project/deptime/)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-DepTime%20upgrade%20check-blue?logo=github)](https://github.com/marketplace/actions/deptime-upgrade-check)
[![CI](https://github.com/cschmertz/deptime/actions/workflows/ci.yml/badge.svg)](https://github.com/cschmertz/deptime/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/github/license/cschmertz/deptime)](https://github.com/cschmertz/deptime/blob/main/LICENSE)
[![Glama](https://glama.ai/mcp/servers/cschmertz/deptime/badges/score.svg)](https://glama.ai/mcp/servers/cschmertz/deptime)

</div>

Python libraries rename and remove things from one release to the next, so a routine dependency update can break code that worked yesterday.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/upgrade-dark.svg">
  <img alt="A terminal. git diff shows requirements.txt updating httpx from 0.27.2 to 0.28.1 and mcp from 1.26.0 to 2.3.0. deptime check-upgrade finds 4 breaks: httpx.Client no longer accepts proxies at app/server.py line 5, try proxy; mcp.server.fastmcp is gone in 2.0.0 at line 2, and with it FastMCP, which is now mcp.server.mcpserver.MCPServer, at lines 2 and 4, and FastMCP.tool at line 8. The command exits with 1." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/upgrade-light.svg" width="760">
</picture>
</p>

## Your coding agent gets it right too

DepTime needs no AI model, but your coding agent can use it. With DepTime's tools, even a small, cheap model catches nearly every break: Claude Haiku 5.5 finds more than Claude Sonnet 5.5 does on its own, and Qwen3.5 9B, a small open model, goes from 44% to 98%.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/models-dark.svg">
  <img alt="A bar chart of the share of 340 real update breaks each one finds, and the share of 7,079 working uses it wrongly flags. Qwen3.5 9B: 44.1% on its own, 97.6% with DepTime; flags 7.4%, then 1.4%. Claude Haiku 5.5: 63.8% on its own, 99.7% with DepTime; flags 0.14%, then 0.16%. Claude Sonnet 5.5 on its own: 93.2%, flags 0.14%. DepTime with no AI model: 98.8%, flags 0.03%." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/models-light.svg" width="760">
</picture>
</p>

<p align="center"><sub><a href="https://github.com/cschmertz/deptime/blob/main/bench/model-alone/upgrades/2026-11h/results-2026-11-30.md">How this was measured</a></sub></p>

- **Facts, not guesses.** Answers come from comparing each library's own code release by release. They show the evidence and are the same every time.
- **Private and free.** Open source (MIT), with no AI model in the loop. It runs on your machine, and your code and errors stay there.
- **Honest about gaps.** When it doesn't cover a package or can't tell, it says so instead of guessing.

**Status:** stable (1.0). The data updates itself twice a day. Spotted a wrong answer? [Report it](https://github.com/cschmertz/deptime/issues/new/choose) and it becomes a test case.

## Get started

You need [uv](https://docs.astral.sh/uv/). Pick the one that fits; they all give the same answers.

**Try it now.** After updating your lockfile or requirements, run this in your project:

```bash
uvx deptime check-upgrade
```

It compares your pinned versions with the last commit and exits with 1 when the update breaks something.

**Check every update pull request.** From Dependabot, Renovate or a person, the GitHub Action marks each line an update breaks and fails the check only when something really breaks ([setup guide](https://github.com/cschmertz/deptime/blob/main/docs/github-action.md)):

```yaml
# .github/workflows/upgrade-check.yml
on:
  pull_request:
    paths: ["**/uv.lock", "**/poetry.lock", "pyproject.toml", "**/requirements*.txt", "**/requirements/**"]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7 # pin to a commit in your own workflows
      - uses: cschmertz/deptime@v1.2.2
```

**Give your coding agent the same answers.** In Claude Code:

```bash
claude mcp add deptime -- uvx deptime mcp
```

Cursor, Codex, VS Code, Claude Desktop and other apps that speak MCP use the same command, `uvx deptime mcp`, in their MCP settings. In Claude Code, the plugin also adds `/deptime:fix-upgrade`, which checks an update and has Claude fix what broke:

```text
/plugin marketplace add cschmertz/deptime
/plugin install deptime@deptime
```

<details>
<summary>Setup notes</summary>

- **The data file.** The first time it starts, DepTime downloads its data (about 55 MB) and keeps it up to date on its own. To stay fully offline, set `DEPTIME_OFFLINE=1`.
- **Making sure your agent uses it.** Paste [this short block](integrations/snippets/agents-md-deptime.md) into your project's `AGENTS.md` (Codex and Cursor read it).
- **Where it runs.** Linux, macOS and Windows, with Python 3.12 to 3.15. From a fresh install to the first answer takes about 10 seconds on Linux and Mac and 20 on Windows ([client tests](https://github.com/cschmertz/deptime/tree/main/bench/s5), [first-start tests](https://github.com/cschmertz/deptime/tree/main/bench/s7)).
- **First start timing out on a Mac?** If your `uv` is the Intel version (an Intel Mac, or Intel Homebrew on an Apple-silicon Mac), the first install has to compile one dependency, which can take a few minutes, longer than most apps wait. Run `uvx deptime --help` once in a terminal first; after that it starts in seconds.
</details>

## What it can tell you

**What an update breaks**, as in the demo at the top: each line, the release that changed it, and what to use instead. On an update pull request, the GitHub Action fails the check and writes the same report, which a second workflow can post as a comment ([setup guide](https://github.com/cschmertz/deptime/blob/main/docs/github-action.md#posting-the-report-as-a-comment-optional)). Here it is on a [real pull request](https://github.com/cschmertz/deptime-demo/pull/1):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/action-pr-dark.png">
  <img alt="A GitHub pull request, Bump httpx to 0.28.1 and mcp to 2.3.0, whose commit has a failed check. The github-actions bot has commented the DepTime upgrade check: 4 breaks found in this project's code. httpx.Client(proxies=) isn't accepted at 0.28.1, try proxy, at app/server.py line 5. mcp.server.fastmcp is gone in 2.0.0, now mcp.server.mcpserver, at line 2, and with it FastMCP, now MCPServer, at lines 2 and 4, and FastMCP.tool at line 8. A collapsed section holds the list for a coding agent." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/action-pr-light.png" width="640">
</picture>

**Fixing what broke.** In Claude Code, `/deptime:fix-upgrade` runs the same check, has Claude fix each line it finds, and checks again until nothing breaks:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/session-dark.svg">
  <img alt="A Claude Code session on the project from the demo at the top. The prompt is /deptime:fix-upgrade. Claude runs deptime check-upgrade, which exits with 1, and reads its report: 4 breaks found in this project's code, httpx 0.27.2 to 0.28.1 and mcp 1.26.0 to 2.3.0. With DepTime's check_symbols tool it confirms that MCPServer and MCPServer.tool exist in mcp 2.3.0 and that httpx.Client accepts proxy and timeout in 0.28.1. It updates app/server.py with 3 additions and 3 removals: the import from mcp.server.fastmcp becomes mcp.server.mcpserver, FastMCP becomes MCPServer, and proxies becomes proxy. It runs the check again and says: The upgrade check now exits 0 with no breaks." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/session-light.svg" width="760">
</picture>

**Why an error happened.** When an import or call into a library fails, your agent (or you, from a terminal) passes the error to DepTime:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/demo-dark.svg">
  <img alt="A terminal. The error is: TypeError: Client.__init__() got an unexpected keyword argument 'proxies'. The command deptime explain --installed httpx==0.28.1 answers that httpx.Client.__init__(proxies) was removed: the last release with it is 0.27.2, the first without it 0.28.0, and it was deprecated in 0.26.0. Use proxy or mounts instead, or pin httpx<=0.27.2." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/demo-light.svg" width="760">
</picture>

In plain words: httpx accepted `proxies` up to 0.27.2 and dropped it in 0.28.0, after warning about it from 0.26.0. Use `proxy` or `mounts` instead, or pin httpx<=0.27.2.

**Whether code is still right.** Your agent can check that a function or argument it remembers still exists in the version you have installed, or ask what changed between two versions, or since a date such as its training cutoff.

**Migrating by hand?** The [rename maps](https://cschmertz.github.io/deptime/) show what well-known migrations (NumPy 2, pandas 2 and 3, Polars 1 and 2, pydantic 2, LangChain 1, the MCP SDK 2, Gradio 6 and more) renamed or removed, and what replaces each name.

## How well it works

Every number here is a **first try**: the test cases and their right answers were collected before DepTime ever saw them.

- **Checking updates:** on the newest test set, it found 336 of 340 breaks in real updates and wrongly flagged 2 of 7,079 uses that still work. For the other 4 breaks it said it couldn't tell rather than guess.
- **On real pull requests:** of 264 Dependabot and Renovate updates, it caught all 13 that broke their project, with 2 false alarms ([results](https://github.com/cschmertz/deptime/blob/main/bench/upgrade-check/prs/results-2026-11-16.md)).
- **Explaining errors:** from 191 real errors in GitHub issues and Stack Overflow, it named the right library, function and release 87% of the time. Claude Sonnet 5.5 and Opus 5.5, answering from memory, got 82% to 84%.
- **Fixing an update:** with `/deptime:fix-upgrade`, Claude fixed 86.7% of 60 broken updates it hadn't seen before, against 76.7% on its own, in about half the steps ([results](https://github.com/cschmertz/deptime/blob/main/bench/agent-fix/qa27/results-2026-11-17.md)).

Its weakest skill is suggesting a replacement: the right one is in its top three about half the time, so every answer says how sure it is.

Every test set and result is in the [benchmark](https://github.com/cschmertz/deptime/blob/main/bench/README.md#results-every-check-first-run-and-now), re-checked automatically on every change. The test sets are also published with a scorer, so any tool or model can be measured the same way: the [API-change benchmark](https://github.com/cschmertz/deptime/blob/main/bench/dataset/README.md).

## What it doesn't do

- **It covers 60 fast-moving packages, not all of PyPI:** the AI and agent stack, web frameworks, data tools and more ([list](https://github.com/cschmertz/deptime/blob/main/docs/coverage.md)). For anything else it says "not covered".
- **It reads code without running it.** A few names that only appear while a library runs can come back as `unknown`.
- **It sees names and arguments, not behaviour.** If a function keeps its name but does something different, DepTime can't tell, so keep running your tests.
- **Python only.**

## How it works

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/how-it-works-dark.svg">
  <img alt="How DepTime works. Built on GitHub: new PyPI releases are read statically and diffed release to release; packages are never imported or run. The only thing that crosses to your machine is one file, index.sqlite.xz. Answered on your machine: deptime mcp answers your agent locally, and your code and errors stay there." src="https://raw.githubusercontent.com/cschmertz/deptime/main/docs/assets/how-it-works-light.svg">
</picture>
</p>

Twice a day, GitHub reads each new release of every covered library (without running it), compares it with the release before, and publishes the result as one signed file ([how to check it](https://github.com/cschmertz/deptime/blob/main/SECURITY.md#verifying-the-index)). DepTime downloads that file and answers every question on your machine, in milliseconds. More in the [architecture doc](https://github.com/cschmertz/deptime/blob/main/docs/04-architecture.md).

**How it differs from docs tools** like [Context7](https://context7.com) and [Ref](https://ref.tools): they show the docs for a version; DepTime tells you when something changed and what replaced it.

## Reference

<details>
<summary>The six tools your agent gets</summary>

| Tool | What it's for |
|---|---|
| `explain_error` | An import or call into a library just failed |
| `check_upgrade` | You're updating a dependency: which lines of your code break? |
| `check_symbols` | Check names and arguments against the version you have installed |
| `diff_versions` | Everything that changed between two versions, or since a date |
| `symbol_history` | The full history of one function or class |
| `coverage` | Which libraries DepTime knows ([list](https://github.com/cschmertz/deptime/blob/main/docs/coverage.md)) |

Every answer says how sure it is and why. The exact inputs and outputs are in the [product spec](https://github.com/cschmertz/deptime/blob/main/docs/03-product-spec.md).
</details>

<details>
<summary>Command line</summary>

```bash
uvx deptime explain --installed httpx==0.28.1 < traceback.txt
uvx deptime history httpx Client.__init__
uvx deptime check httpx 0.28.1 'httpx.Client:proxies,proxy'
uvx deptime diff httpx 0.27.2 0.28.1
uvx deptime diff pydantic 2024-06-01              # everything since a date
uvx deptime check-upgrade                         # what the lockfile change breaks; exit 1 on a break
uvx deptime index status | pull
```
</details>

<details>
<summary>Hosting it yourself</summary>

For web apps that only accept a URL, run `deptime serve` on any container host (a `Dockerfile` and `fly.toml` are included). See [self-hosting](https://github.com/cschmertz/deptime/blob/main/docs/05-self-hosting.md).
</details>

## Contributing

The most helpful thing you can send is a wrong answer: each one becomes a test case. See [CONTRIBUTING.md](https://github.com/cschmertz/deptime/blob/main/CONTRIBUTING.md). To work on the code:

```bash
uv sync && uv run pytest
```

**Built on** [griffe](https://github.com/mkdocstrings/griffe), which reads the libraries' code.

**More:** [Product spec](https://github.com/cschmertz/deptime/blob/main/docs/03-product-spec.md) · [Architecture](https://github.com/cschmertz/deptime/blob/main/docs/04-architecture.md) · [Privacy & security](https://github.com/cschmertz/deptime/blob/main/docs/08-privacy-and-security.md) · [Benchmark](https://github.com/cschmertz/deptime/blob/main/bench/README.md) · [Changelog](https://github.com/cschmertz/deptime/blob/main/CHANGELOG.md) · [License (MIT)](https://github.com/cschmertz/deptime/blob/main/LICENSE)

<!-- mcp-name: io.github.cschmertz/deptime -->
