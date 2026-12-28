# Tournament brackets (`edh.brackets`)

Tournament stages played many times with a chance for each series: each team's chance of every final placement.
Double elimination (the RLCS 2027 Kick-Off), including brackets that stop at their qualifiers (the RLCS Opens' GSL
groups); the RLCS 2027 Swiss format (16 teams, the Club Championship's Opens and Finale; other Swiss formats aren't
covered); the 8-team hybrid elimination that ends the Opens and the Finale (the AFL Final Eight); a Club League Open
from its GSL groups to the cut (each team's chance of a Club League spot). A bracket's outlook is
drawn as a predicted bracket. How it works: [`_docs/brackets.md`](/_docs/brackets.md).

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

- `from_lpdb` takes the page's matches (`match2bracketdata`, `match2opponents`), played or not: seeds are the opponents
  named in the upper bracket, winners follow the links Liquipedia records, losers drop by the rules in
  [Where losers drop](/_docs/brackets.md#where-losers-drop) (Liquipedia doesn't record drops). An open slot no upper
  round fits, upper losers with nowhere to go, or a slot no team fills, raise `DataSourceError`. A page holding several
  brackets (an Open's GSL groups and hybrid bracket) is split by the match id's prefix (`<bracket>_R01-M001`)
- `simulate` asks `series_chance` once per pair and match, and the same `seed` gives the same shares. Placements
  (`placements`) come from where a team leaves: the winners going nowhere first (the champion, or the qualifiers,
  upper bracket first), then the eliminated, the latest round best. Teams leaving together share a range (`5-6`), or
  split it by seed with `seed_order` (`layout_seeds` reads it from a bracket seeded in its first round)

### GSL group (RLCS Opens)

```python
from edh.brackets.bracket import layout_seeds

with open_client() as client:  # an Open's main page holds both GSL groups and the hybrid bracket
    matches = fetch_bracket(client, 'rocketleague', 'Rocket_League_Championship_Series/Club_Championship/2027/Kick-Off/Europe')
group = from_lpdb(match for match in matches if match.match2id.startswith('KUumUVuyjK_'))
shares = simulate(group, series_chance, samples=20_000, seed_order=layout_seeds(group))  # {team: {'1': ..., '8': ...}}
```

Places 1 to 4 qualify (1-2 from the upper bracket, 3-4 from the lower one), split by seed as the rulebook breaks ties.

### Hybrid elimination (RLCS Opens and Club Finale)

```python
from edh.brackets.bracket import hybrid_from_lpdb

hybrid = hybrid_from_lpdb(match for match in matches if match.match2id.startswith('Hwenmue5CH_'))
shares = simulate(hybrid, series_chance, samples=20_000)  # {team: {'1': ..., '2': ..., '3-4': ..., '7-8': ...}}
```

`hybrid_from_lpdb` takes the 9 matches of the bracket and only reads their teams and ids: the structure is the
rulebook's ([Hybrid elimination](/_docs/brackets.md#hybrid-elimination)), since Liquipedia leaves the upper group
unlinked. Other matches, or a group match without its two teams, raise `DataSourceError`. All series are best of 7.

### Club League Open: spots (RLCS 2027)

```python
from edh.brackets.bracket import results
from edh.brackets.opens import open_from_lpdb, simulate_open
from edh.brackets.simulate import with_results

with open_client() as client:  # the Open's main page: both GSL groups and the last stage
    matches = fetch_bracket(client, 'rocketleague', 'Rocket_League_Championship_Series/Club_Championship/2027/Club_League/Europe/Open')
league_open = open_from_lpdb(matches)


def series_chance(first, second, match):
    """The chance that `first` wins this match (GSL groups' matches are in `league_open.groups`: pick the length)."""
    return 0.5


chances = simulate_open(league_open, with_results(series_chance, results(matches)), samples=20_000, seed=0)
chances  # {team: chance of a Club League spot}, adding up to the region's spots
```

- Starts from the GSL groups: their 16 teams must be on the page (after the Swiss stage), else `DataSourceError`; so
  does a last stage of no known shape. Shapes, pairings and spots: [League Open](/_docs/brackets.md#league-open)
- `with_results` keeps the matches already played, GSL groups and last stage alike

### Swiss stage (RLCS 2027 format)

```python
from edh.brackets.swiss import SwissResult, pair_round, simulate_swiss, standings

seeds = ['Team 1', 'Team 2', ...]  # the 16 teams by seed, best first


def series_scores(first, second, stage_round):
    """The chance of each final score (games of `first`, of `second`), e.g. predictions.series.score_distribution."""
    return {(3, 0): 0.125, (3, 1): 0.1875, (3, 2): 0.1875, (2, 3): 0.1875, (1, 3): 0.1875, (0, 3): 0.125}


shares = simulate_swiss(seeds, series_scores, samples=20_000, seed=0)
shares.records  # {team: {'3-0': ..., '3-1': ..., '3-2': ..., '2-3': ..., '1-3': ..., '0-3': ...}}: 3 wins advance
shares.places  # {team: {'1': ..., ..., '16': ...}}
```

- `series_scores` gives final scores, not only a winner (places rank on game difference: see the
  [Swiss stage](/_docs/brackets.md#swiss-stage) rules)
- `pair_round(seeds, results)` gives the next round's series from the `SwissResult`s played so far (round 1 with
  none, nothing once the stage is over), `standings(seeds, results)` the final order. Fewer or more than 16 distinct
  seeds, or a tied series, raise `DataSourceError`
- Seeds: once round 1 is on Liquipedia, match $k$ lists seed $k$ first and seed $k + 8$ second

### Card: predicted bracket

```python
import datetime as dt
from pathlib import Path

from edh.brackets.bracket import results
from edh.brackets.simulate import predicted_path, with_results
from edh.visuals.brackets.cards import BracketOutlook, CardInfo, export_bracket_cards

played = results(matches)  # the matches already played: both teams, winner, scores, day
chance = with_results(series_chance, played)  # played matches keep their real winner
outlook = BracketOutlook(predicted_path(bracket, chance), played)
info = CardInfo(event='Club Kick-Off', season='RLCS 2027', wiki='rocketleague', format_rule='Double elimination',
                method_note='Elo on players', as_of=dt.date.today())
export_bracket_cards(outlook, info, Path('cards'))  # bracket.png
```

- `results` keeps the finished matches with a winner and both teams; scores are games won, or the walkover status
  (`W`, `FF`). `with_results` raises `DataSourceError` when a played match's winner is not one of the two teams the
  bracket puts there (a drop that went elsewhere)
- The predicted bracket (2560×1440): every match laid out as on Liquipedia, with the teams `predicted_path` puts
  there (every favorite wins, the first team on an even chance) and each side's series chance; played matches show
  their score. Simulated places are not drawn: a place depends on every other result played at the same time, so the
  path is what the card shows
- `CardInfo` holds the theme, the organizers and the logos (`edh.visuals.logos.download_logos`), all optional. The
  PNGs need Playwright's Chromium (`uv run playwright install --only-shell chromium`). The templates are public:
  [`edh/visuals/brackets/templates/`](/edh/visuals/brackets/templates/)

The Kick-Off's cards: `uv run python -m _scripts.kickoff_cards_2027` draws every frozen file with every model and
identity (narrowed by `--frozen`, `--model`, `--identity`), into
`_data/predictions/kickoff_2027/cards/<day>/<file>/<model>_<identity>/` (gitignored); the footer names the file.

## Module map

| Module               | Role                                                                                                                                                         |
|----------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `bracket.py`         | `Source`, `BracketMatch`, `fetch_bracket` (LPDB), `from_lpdb` (links, seeds, drops), `hybrid_from_lpdb`, `hybrid_rounds`, `teams`, `layout_seeds`, `results` |
| `simulate.py`        | `simulate` (Monte Carlo, numpy draws), `play` (one draw), `check_order`, `placements`, `placed`, `with_results`, `predicted_path` (`Meeting`)                |
| `opens.py`           | `LeagueOpen`, `open_from_lpdb` (GSL groups, last stage by shape), `simulate_open` (each team's Club League spot chance)                                      |
| `swiss.py`           | `pair_round`, `standings`, `simulate_swiss` (records, places), `SwissResult`, `SwissShares`                                                                  |

The card lives in [`edh/visuals/brackets/`](/edh/visuals/brackets/): `cards.py` (`BracketOutlook`, `CardInfo`, the
predicted bracket, `export_bracket_cards`) and `layout.py` (each match's position, round
headings and links on a `Canvas`).
