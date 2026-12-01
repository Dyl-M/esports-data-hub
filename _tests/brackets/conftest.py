"""Brackets in LPDB's shape, small enough to check by hand, and the played GSL groups of the Kick-Off Opens."""

# Standard library
import json

# Third-party
from liquipydia import Match

# Local
from ..conftest import FIXTURES_DIR


def gsl_groups():
    """The six played GSL groups of the RLCS 2027 Kick-Off Opens (EU, NA, SAM), by `<region>/<bracket id>`."""
    played = json.loads((FIXTURES_DIR / 'lpdb' / 'rlcs_2027_kickoff_gsl.json').read_text(encoding='utf-8'))
    return {group: [Match.model_validate(row) for row in rows] for group, rows in played.items()}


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
