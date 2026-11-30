# Tournament brackets (`edh.brackets`)

Brackets played many times with a chance for each series: each team's chance of every final placement. Double
elimination first (the RLCS 2027 Kick-Off); Swiss, GSL and hybrid stages are to come. How it works:
[`_docs/brackets.md`](/_docs/brackets.md).

## Setup

The [shared setup](/README.md#setup), including an LPDB API key: the bracket is read from its Liquipedia page. The
package doesn't rate teams: the caller gives the series chances (e.g. from the
[rating predictions](/edh/predictions/README.md)).

## Usage

```python
from edh.brackets.bracket import fetch_bracket, from_lpdb
from edh.brackets.simulate import simulate
from edh.lpdb import open_client

with open_client() as client:
    bracket = from_lpdb(fetch_bracket(client, 'rocketleague', 'Rocket_League_Championship_Series/Club_Championship/2027/Kick-Off'))


def series_chance(first, second, match):
    """The chance that `first` wins this match (its id, `match.lower`: pick the series length per round)."""
    return 0.5


shares = simulate(bracket, series_chance, samples=20_000, seed=0)  # {team: {'1': ..., '2': ..., '5-6': ...}}
```

- `from_lpdb` takes the page's matches (`match2bracketdata`, `match2opponents`): seeds are the opponents already named,
  winners follow the links Liquipedia records, losers drop by the reversed cross (Liquipedia doesn't record drops). An
  open slot no upper round fits, or a slot no team fills, raises `DataSourceError`
- `simulate` asks `series_chance` once per pair and match, and the same `seed` gives the same shares. Placements are
  derived from the round of the match that eliminates a team (`placements`), best first

The [Kick-Off notebook](/_notebooks/kickoff_2027.py) runs it with the frozen forecasts: best of 5 for Upper Bracket
rounds 1 and 2, best of 7 for the rest.

## Module map

| Module        | Role                                                                                          |
|---------------|-----------------------------------------------------------------------------------------------|
| `bracket.py`  | `Source`, `BracketMatch`, `fetch_bracket` (LPDB), `from_lpdb` (links, seeds, drops), `teams`  |
| `simulate.py` | `simulate` (Monte Carlo, numpy draws), `placements` (place of each eliminating match's loser) |
