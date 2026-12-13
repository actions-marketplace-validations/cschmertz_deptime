# Keywords that go into a catch-all (DT-QA-30)

**Question:** when code passes a keyword that a function takes only through its `**kwargs` catch-all, DepTime counts
it as accepted (`_accepts_kwarg` in `query.py`). How often does real code do that, how often does it hide a break, and
what would two other answers change?

Issue #89 found two real tracebacks of this kind that DepTime doesn't answer: `Table(..., autoload=True)` on
SQLAlchemy 2.0.7 and `create_engine(..., encoding=...)` on 2.0.2. Both functions take `**kw`, and SQLAlchemy checks
the names itself at run time, so no signature ever names either keyword. Asked directly, `check_symbols` says both
functions are present with no rejected keywords, which reads as "this still works".

**This page was committed before any labelled use was scored.** `catchall.py`, which implements it, is committed
before its first scored run. Both parts are scored once, and that first score is reported whichever way it comes out
(`BACKLOG.md`, rule 1). Nothing here changes DepTime's answers.

**What was seen first:** the published index's rows for two SQLAlchemy functions, while finding out why #89's cases
fail. `Table.__init__` is `(*args, **kw)` in 1.4, with `autoload` deprecated "and will be removed in version 2.0";
from 2.0.0 it names its parameters, still ends in `**kw`, and deprecates nothing. `create_engine` is `(url, **kwargs)`
in every release; 1.4 deprecates `case_sensitive`, `convert_unicode`, `empty_in_strategy` and `strategy` through it,
2.0.0 only `empty_in_strategy`, `implicit_returning` and `strategy`. No labelled use was looked at.

## Data

- **The index:** the published index on the day of the run. Its build time goes in the results.
- **The labelled uses:** the eight holdout use sets (`../holdout/2026-11` to `2026-11h`) and the update pull requests
  (`../upgrade-check/prs`). Only `call` uses labelled `works` or `breaks` that pass at least one keyword, each counted
  once per upgrade, as `../holdout/score.py` counts them.
- **DepTime:** the commit the run is made at.

## Part 1: the index

Over every public callable with a signature (spans and class members, as `check_symbols` reads them):

1. **Catch-alls:** how many callables take `**kwargs` at their newest indexed release, of how many with a signature;
   by package.
2. **Keywords deprecated through a catch-all:** an entry of `deprecated_params` naming an argument the signature
   doesn't name, on a signature that takes `**kwargs`. Counted as distinct (package, callable, keyword).
3. **Of those, the ones whose text names a release:** the warning matches `removed in [version] <v>`, `<v>` a
   version (`2.0`, `v3`, `0.40.0`); "a future release" doesn't count.
4. **Warning gone:** a keyword from (2) whose next span of the same callable, starting at the very next indexed release,
   still takes `**kwargs`, doesn't name the keyword and no longer deprecates it. Counted as events, by package. Left
   out: a next span without `**kwargs` (DT-CORE-64 already answers that case) and one that names the keyword. Of
   the events whose text named a release in (3), how many lose the warning in that release's series (`2.0` -> any
   2.0.x).

## Part 2: the labelled uses

Each keyword-bearing call use is asked of `check_symbols` at its `to` release, one use per query, as `score.py` asks.
During the query, `catchall.py` records what `_accepts_kwarg` decided for each of the use's keywords. Each keyword is
then:

- **named:** the signature at `to` names it;
- **caught:** the signature doesn't name it and takes `**kwargs`;
- **rejected:** DepTime reports it in `rejected_kwargs`;
- **no signature:** DepTime has no signature for the call at `to`, so it checks no keyword.

A use DepTime doesn't answer (`not_indexed`, `unknown`) or reports `missing` is counted apart, not classed.

Reported:

- **R1, how common:** keyword-bearing call uses, and those with at least one caught keyword, by label (`works`,
  `breaks`), by set, and for the ten packages with the most.
- **R2, what it hides:** the breaks `check_symbols` doesn't flag (abstentions counted as not flagged, as the sets'
  READMEs count them), and how many of them have a caught keyword. For each of those, whether the label's `change`
  and `detail` name the caught keyword, read by hand and listed.
- **R3, "can't tell":** if every caught keyword were answered `unknown` for that keyword, how many working uses and
  how many breaks would get one; per upgrade, the median and the 90th percentile.
- **R4, "warning gone":** a caught keyword is flagged as removed if an indexed release before `to` took it through the
  same callable's `**kwargs` with a deprecation naming it, and `to` no longer deprecates it. Counted: breaks it finds
  that `check_symbols` doesn't flag, breaks it finds that are already flagged, and working uses it flags. **R4-stated**
  counts the same with one more condition: the deprecation's text names a release, and `to` is in that release's
  series or later.

The two cases from #89 are run through R3 and R4 too, and reported apart: they are why this was measured.

## Decisions, fixed now

- **"Warning gone" (R4) becomes a fix issue** if (a) Part 1 finds warning-gone events in at least 3 packages (rule 4:
  a shape several packages share), and (b) on the labelled uses, its new flags are at least 80% breaks and it adds at
  most 0.1 points to any set's false-positive rate. If it flags nothing in the labelled uses, (b) holds and the
  decision rests on (a). If R4-stated meets (b) and R4 doesn't, R4-stated is the rule. The answer is at `medium`
  confidence: the warning going away is the evidence, not a signature.
- **"Can't tell" (R3):** `check_symbols` gets a per-keyword "can't tell" (an added field, which the contract allows)
  if at most 20% of working keyword-bearing call uses would get one. `check_upgrade` lists them use by use only if at
  most 5% would; between 5% and 20% it gives one line with the count. Above 20%, nothing changes and the result goes
  to the maintainer: a narrower rule needs its own protocol.
- Whatever comes out, the results go in `results-<date>.md` beside this page and one line in `BACKLOG.md`.
