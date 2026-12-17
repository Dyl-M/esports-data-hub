![Esports Data Hub: a collection of projects around data through esports competitions](.github/assets/banner.png)

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json&style=flat-square)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=flat-square)](https://github.com/astral-sh/ruff)
[![License](https://img.shields.io/github/license/Dyl-M/esports-data-hub?style=flat-square)](LICENSE)

![Status](https://img.shields.io/badge/status-in%20development-orange?style=flat-square)
[![Test & Coverage](https://img.shields.io/github/actions/workflow/status/Dyl-M/esports-data-hub/test-coverage.yml?branch=main&label=Test%20%26%20Coverage&style=flat-square&logo=github-actions&logoColor=white)](https://github.com/Dyl-M/esports-data-hub/actions/workflows/test-coverage.yml)
[![DeepSource](https://app.deepsource.com/gh/Dyl-M/esports-data-hub.svg/?label=active+issues&show_trend=true&token=TOKEN)](https://app.deepsource.com/gh/Dyl-M/esports-data-hub/)
[![DeepSource](https://app.deepsource.com/gh/Dyl-M/esports-data-hub.svg/?label=code+coverage&show_trend=true&token=TOKEN)](https://app.deepsource.com/gh/Dyl-M/esports-data-hub/)

## Projects

**Esports Data Hub** (EDH) gathers several data projects built on esports competition results, each in its own
subpackage of `edh` with its own README, sharing the same tooling and data sources. Match data comes from
[Liquipedia](https://liquipedia.net/) through [`liquipydia`](https://github.com/Dyl-M/liquipydia).

| Project                                         | Package           | Status                                 |
|-------------------------------------------------|-------------------|----------------------------------------|
| [League play scenarios](#league-play-scenarios) | `edh.scenarios`   | In use                                 |
| [Rating predictions](#rating-predictions)       | `edh.predictions` | Started: baselines, forecasts          |

### League play scenarios

Given the results already played in a round-robin league, works out how each team can finish once the remaining series
are played, exactly or by Monte Carlo sampling, and renders the outlook as a shareable card. By default every possible
score of a remaining series counts as equally likely, so the shares describe what is still open, not predictions;
`--odds model` weights the scores by the rating predictions' forecasts instead.

Targets: Coupe de France Slash 2026 and the League Play of the RLCS 2027 Club Championship (its seven regional leagues
are configured, waiting for the schedule). It succeeds
[`league-play-scenarios`](https://github.com/Dyl-M/league-play-scenarios).

```bash
uv run python -m edh.scenarios.run cdf_slash_2026 --visual     # fetch from Liquipedia, evaluate, render the card
uv run python -m edh.scenarios.run cdf_slash_2026 --source csv # offline, from the saved results.csv
```

- **[Running it](edh/scenarios/README.md)**: leagues and `league.json`, every option, method choice, outputs, the
  outlook card
- **[How it works](_docs/scenarios.md)**: probability model, tiebreakers, the math of the exhaustive, winners-first
  and Monte Carlo methods, aggregation

### Rating predictions

Per-game win probabilities learned from past results, which can replace the equally likely scores of the league play
scenarios (`--odds model`).
It holds the match history (Rocket League tiers 1 to 3 since September 2023, fetched from Liquipedia and cached
locally), the lineups ratings follow (a core of players kept together, whatever the team is called), and four rating
baselines (uniform, Elo, Glicko-2, Bradley–Terry) compared by a walk-forward evaluation, with adjustments against
ratings inflated by weak opposition (regions' strength, roster continuity over the off-season, qualifiers' weight) and
a blend of Elo, Glicko-2 and Bradley–Terry, the best of them.
They also forecast matches not played yet, and freeze every pair of an event's teams before it starts.

```bash
uv run python -m edh.predictions.run        # update the local match history, then summarize it
uv run python -m edh.predictions.evaluate   # tune and score the rating baselines, save the report
uv run python -m edh.predictions.predict "Team Vitality" "Team Falcons"   # forecast (after a --tune run)
uv run python -m _scripts.freeze_kickoff_2027   # freeze the RLCS 2027 Kick-Off's forecasts, once
uv run marimo run _notebooks/rating_models.py   # compare the rating models (after `uv sync --group notebooks`)
uv run marimo run _notebooks/kickoff_2027.py    # the Kick-Off's frozen forecasts: power ranking, bracket simulated
uv run python -m _scripts.kickoff_cards_2027    # the Kick-Off's placement card and predicted bracket (PNG)
```

- **[Running it](edh/predictions/README.md)**: history scope, cache, updates, reading the matches and lineups from
  Python, the evaluation, its report and notebook, forecasts, frozen forecasts
- **[How it works](_docs/predictions.md)**: lineup identity (renames, roster changes, national teams), seasons, the
  rating models, the walk-forward evaluation and its scores, forecasts
- **Brackets** ([running](edh/brackets/README.md), [how it works](_docs/brackets.md)): tournament stages rebuilt from
  Liquipedia and played many times with the forecasts (double elimination, Swiss, GSL groups, hybrid elimination),
  drawn as a placement card and a predicted bracket

## Setup

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.13.

```bash
uv sync                                          # install dependencies (dev tools included)
uv run playwright install --only-shell chromium  # once, only to render cards
```

Liquipedia data needs an [LPDB API key](https://liquipedia.net/api), read from the `LPDB_API_KEY` environment variable,
or else from the `lpdb` field of `.tokens/local_keys.json` (gitignored):

```json
{
  "lpdb": "<your key>"
}
```

Each project's README lists what it needs on top of this.

## Repository structure

```
esports-data-hub/
├── .github          # Workflows (tests & coverage, license year, release), Dependabot, PR template, CODEOWNERS, banner
├── _data            # One folder per league (league.json, results.csv, event.json), predictions/ reports, frozen files
├── _docs            # How each project works: models and math, independent of the code
├── _notebooks       # Marimo notebooks (Plotly charts with their context): rating models, Kick-Off forecasts
├── _scripts         # One-off scripts for given events (the RLCS 2027 Kick-Off's frozen forecasts and cards)
├── _tests           # Pytest test suite, CSV / recorded Liquipedia / placeholder visual fixtures, shared configuration
└── edh              # Main application package: exceptions, paths, brand, lpdb (shared Liquipedia access), cli
    ├── brackets     # Tournament stages played many times: each team's chance of every place, the predicted path
    ├── predictions  # Rating predictions: match history (.cache/lpdb/), lineups, rating models, evaluation, forecasts, CLIs
    ├── scenarios    # League play scenarios: config, standings / tiebreakers, engine, winners-first, report, CLI
    │   └── sources  # Result sources: Liquipedia (through liquipydia) and CSV, event details snapshot
    └── visuals      # Every card on shared tools: theme, logos, brand, Jinja2 rendering, PNG export (Playwright)
        ├── brackets # Placement card and predicted bracket, laid out as on Liquipedia
        └── outlook  # League play scenarios' outlook card
```

## Development

```bash
uv run pytest -m "not integration and not browser"   # tests run by CI (see below)
uv run ruff check .                                  # lint
uv run ruff format --check .                         # format check
uv run mypy edh                                      # type check
```

Two opt-in test markers stay out of CI: `integration` calls the live Liquipedia API (needs an LPDB API key), `browser`
renders cards with Playwright's Chromium.

> Code is reviewed by the [DeepSource](https://deepsource.io/) bot.
