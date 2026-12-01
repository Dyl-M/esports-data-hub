"""Draw the RLCS 2027 Kick-Off's cards: the placement card (every social format) and the predicted bracket.

The bracket is read live from Liquipedia, its played matches kept; the rest is played with the frozen forecasts
(`_data/predictions/kickoff_2027/frozen.json`): best of 5 up to the Upper Bracket quarterfinals and Lower Bracket
round 2, best of 7 after. The model and identity default to the frozen pick with the lowest tuning log loss. Run as
`uv run python -m _scripts.kickoff_cards_2027 [--model elo --identity players] [--samples 20000]`; writes
`_data/predictions/kickoff_2027/cards/<day of the latest result>/` (gitignored), logos in `.../kickoff_2027/logos/`.
"""

# Standard library
import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

# Third-party
from liquipydia import LiquipediaClient, LiquipediaError, Match, TeamTemplate, Tournament

# Local
from _scripts.freeze_kickoff_2027 import FOLDER, PAGE, frozen_path
from edh import paths
from edh.brackets.bracket import BracketMatch, fetch_bracket, from_lpdb, results, round_of
from edh.brackets.simulate import SeriesChance, predicted_path, simulate, with_results
from edh.exceptions import DataSourceError, EsportsDataHubError
from edh.lpdb import open_client
from edh.predictions.constants import FORECAST_JSON, PREDICTIONS_FOLDER, WIKI
from edh.predictions.freeze import best_pick, game_chances
from edh.predictions.series import series_probability
from edh.scenarios.sources.liquipedia import parse_organizers, team_logo_url
from edh.visuals.brackets.cards import BracketOutlook, CardInfo, export_bracket_cards
from edh.visuals.logos import download_logos
from edh.visuals.models import Theme

EVENT_LOGO = 'https://liquipedia.net/commons/images/f/fe/RLCS_Club_Championship_2027_Kick-Off_darkmode.png'
THEME = Theme(  # the RLCS 2027 graphite and blue heat, gold accent from the Kick-Off's artwork
    background='#0e0e10',
    surface='#1b1b1f',
    line='#2c2c32',
    text='#f2f2f4',
    muted='#8e8e97',
    heat='#1f7fbf',
    accent='#f0a238',
    glow='#f0a2382e',
)
# Best of 5 (rulebook, Dec 1, 2026): Upper Bracket rounds 1-2 and quarterfinals, Lower Bracket rounds 1-2, as
# (lower, LPDB round); the rest best of 7
BO5_ROUNDS = frozenset({(False, 'R01'), (False, 'R02'), (False, 'R04'), (True, 'R02'), (True, 'R03')})
SAMPLES = 20_000
MODEL_NAMES = {'uniform': 'Uniform', 'elo': 'Elo', 'glicko2': 'Glicko-2', 'bradley_terry': 'Bradley-Terry'}

logger = logging.getLogger(__name__)


def series_chance(games: dict[tuple[str, str], float]) -> SeriesChance:
    """Return the Kick-Off's series chance from per-game chances: best of 5 or 7 by round.

    Args:
        games: The chance that the first team of an ordered pair wins a game.

    Returns:
        The chance that a match's first team wins the series.
    """

    def chance(first: str, second: str, match: BracketMatch) -> float:
        """The first team's chance to win this match's series."""
        best_of = 5 if (match.lower, round_of(match.match_id)) in BO5_ROUNDS else 7
        return series_probability(games[first, second], best_of // 2 + 1)

    return chance


def main(argv: Sequence[str] | None = None) -> int:
    """Draw the Kick-Off's cards and log where they went.

    Args:
        argv: Command line arguments (None reads `sys.argv`).

    Returns:
        The exit code: 0 on success, 1 on error.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--model', help='rating model of the frozen file (default: lowest tuning log loss)')
    parser.add_argument('--identity', help='identity it rates (with --model)')
    parser.add_argument('--samples', type=int, default=SAMPLES, help=f'brackets simulated (default {SAMPLES:,})')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
    for name in ('httpx2', 'httpcore2'):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        written = _draw(args.model, args.identity, args.samples)
    except EsportsDataHubError as error:
        logger.error('%s', error)
        return 1
    logger.info('Kick-Off cards: %s', ', '.join(str(path) for path in written))
    return 0


def _draw(model: str | None, identity: str | None, samples: int) -> list[Path]:
    """Read the frozen forecasts and the live bracket, then draw the cards."""
    frozen = json.loads(frozen_path().read_text(encoding='utf-8'))
    if model is None or identity is None:
        tunings = sorted((paths.DATA_DIR / PREDICTIONS_FOLDER).glob(f'*/{FORECAST_JSON}'))
        model, identity = best_pick(frozen, [json.loads(path.read_text(encoding='utf-8')) for path in tunings])
    with open_client() as client:
        matches = fetch_bracket(client, WIKI, PAGE)
        organizers, team_urls = _event(client, matches)
    bracket = from_lpdb(matches)
    played = results(matches)
    chance = with_results(series_chance(game_chances(frozen, model, identity)), played)
    outlook = BracketOutlook(
        simulate(bracket, chance, samples=samples), predicted_path(bracket, chance), played, samples
    )
    folder = paths.DATA_DIR / PREDICTIONS_FOLDER / FOLDER
    as_of = max((result.played_on for result in played.values() if result.played_on), default=dt.date.today())
    info = CardInfo(
        event='Club Kick-Off',
        season='RLCS 2027',
        wiki=WIKI,
        format_rule='Double elimination · Bo5 to UB QF / LB R2, Bo7 after',
        method_note=f'{MODEL_NAMES.get(model, model)} on {identity}, forecasts frozen {frozen["frozen_at"][:10]}',
        as_of=as_of,
        organizers=organizers,
        theme=THEME,
        logos=download_logos(EVENT_LOGO, team_urls, folder / 'logos'),
    )
    logger.info('%s on %s, %d series left', model, identity, outlook.remaining)
    return export_bracket_cards(outlook, info, folder / 'cards' / as_of.isoformat())


def _event(client: LiquipediaClient, matches: list[Match]) -> tuple[tuple[str, ...], dict[str, str]]:
    """The event's organizers, and each team's logo address from the team template LPDB gives it in the bracket."""
    templates = {
        str(opponent['name']): str(opponent['template'])
        for match in matches
        for opponent in match.match2opponents or []
        if isinstance(opponent, dict) and opponent.get('name') and opponent.get('template')
    }
    try:
        response = client.tournaments.list(WIKI, pagename=PAGE, query='pagename, organizers')
        organizers = (
            parse_organizers(Tournament.model_validate(response.result[0]).organizers) if response.result else ()
        )
        urls = {}
        for team, template in templates.items():
            found = client.team_templates.get(WIKI, template).result
            url = team_logo_url(TeamTemplate.model_validate(found[0])) if found else ''
            if url:
                urls[team] = url
    except LiquipediaError as error:
        raise DataSourceError(f'Liquipedia request failed for {PAGE}: {error}') from error
    return organizers, urls


if __name__ == '__main__':
    sys.exit(main())
