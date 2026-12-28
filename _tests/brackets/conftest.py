"""Brackets in LPDB's shape, small enough to check by hand, and the played brackets of the Kick-Off Opens."""

# Standard library
import json

# Third-party
from liquipydia import Match

# Local
from ..conftest import FIXTURES_DIR


def _played(name):
    """A fixture of played brackets, as LPDB matches by bracket."""
    played = json.loads((FIXTURES_DIR / 'lpdb' / name).read_text(encoding='utf-8'))
    return {bracket: [Match.model_validate(row) for row in rows] for bracket, rows in played.items()}


def gsl_groups():
    """The six played GSL groups of the RLCS 2027 Kick-Off Opens (EU, NA, SAM), by `<region>/<bracket id>`."""
    return _played('rlcs_2027_kickoff_gsl.json')


def hybrid_brackets():
    """The four played hybrid elimination brackets of the RLCS 2027 Kick-Off Opens, by region."""
    return _played('rlcs_2027_kickoff_hybrid.json')


def league_opens():
    """The last stages of four RLCS 2027 Club League Opens, not played yet: one of each shape, by region."""
    return _played('rlcs_2027_league_open.json')


def recorded_chance(matches):
    """A series chance where the winner Liquipedia records for each of these played matches wins it."""
    winners = {match.match2id: max(match.match2opponents, key=lambda side: side['score'])['name'] for match in matches}

    def chance(first, _second, match):
        """1 if the first team listed won this match on Liquipedia, else 0."""
        return 1.0 if winners[match.match_id] == first else 0.0

    return chance


def replay(bracket, matches):
    """The bracket's slots filled with the winners and losers LPDB recorded; each match's teams, in slot order."""
    recorded = {match.match2id: [(side['name'], side['score']) for side in match.match2opponents] for match in matches}
    winners: dict[str, str] = {}
    losers: dict[str, str] = {}
    played: dict[str, list[str]] = {}
    for match in bracket:
        played[match.match_id] = [
            slot.value if slot.kind == 'seed' else (winners if slot.kind == 'winner' else losers)[slot.value]
            for slot in match.slots
        ]
        (first, first_score), (second, second_score) = recorded[match.match_id]
        winners[match.match_id], losers[match.match_id] = (
            (first, second) if first_score > second_score else (second, first)
        )
    return played, {match_id: [first, second] for match_id, [(first, _), (second, _)] in recorded.items()}


def record(match_id, section='upper', upper='', feeders=(), names=('', '')):
    """An LPDB match of a bracket: where its winner goes, the matches feeding its slots (in slot order), its opponents.

    A feeder `None` leaves its slot to a seed or a dropping loser; the others fill their slot in order.
    """
    edges = [
        {'opponentIndex': index, 'lowerMatchIndex': position}
        for position, index in enumerate(index for index, feeder in enumerate(feeders) if feeder)
    ]
    data = {
        'bracketsection': section,
        'upperMatchId': f'B_{upper}' if upper else '',
        'lowerMatchIds': [f'B_{feeder}' for feeder in feeders if feeder],
        'loweredges': edges,
    }
    return Match.model_validate(
        {'match2id': f'B_{match_id}', 'match2bracketdata': data, 'match2opponents': [{'name': name} for name in names]}
    )


def four_teams():
    """A 4-team double elimination: A-D and B-C, the upper final, the losers' match, the lower final, the final."""
    return [
        record('R01-M001', upper='R02-M001', names=('A', 'D')),
        record('R01-M002', upper='R02-M001', names=('B', 'C')),
        record('R02-M001', upper='R04-M001', feeders=('R01-M001', 'R01-M002')),
        record('R02-M002', 'lower', upper='R03-M001'),
        record('R03-M001', 'lower', upper='R04-M001', feeders=(None, 'R02-M002')),
        record('R04-M001', upper='', feeders=('R02-M001', 'R03-M001')),
    ]


def six_teams():
    """A 6-team double elimination shaped like the Kick-Off: C-F and D-E first, then A and B, then crossing drops."""
    return [
        record('R01-M001', upper='R02-M001', names=('C', 'F')),
        record('R01-M002', upper='R02-M002', names=('D', 'E')),
        record('R02-M001', upper='R03-M001', feeders=(None, 'R01-M001'), names=('A', '')),
        record('R02-M002', upper='R03-M001', feeders=(None, 'R01-M002'), names=('B', '')),
        record('R02-M003', 'lower', upper='R03-M002'),
        record('R02-M004', 'lower', upper='R03-M002'),
        record('R03-M001', upper='R05-M001', feeders=('R02-M001', 'R02-M002')),
        record('R03-M002', 'lower', upper='R04-M001', feeders=('R02-M003', 'R02-M004')),
        record('R04-M001', 'lower', upper='R05-M001', feeders=(None, 'R03-M002')),
        record('R05-M001', upper='', feeders=('R03-M001', 'R04-M001')),
    ]
