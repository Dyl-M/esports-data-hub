"""Tests for edh/predictions/freeze.py - frozen forecasts of every pair of an event's teams."""

# Standard library
import datetime as dt
import json

# Third-party
import pytest
from liquipydia import LiquipediaError

# Local
from edh.brackets.bracket import Result
from edh.exceptions import ConfigurationError, DataSourceError
from edh.predictions import freeze
from edh.predictions.constants import POOL_GROUPS
from edh.predictions.evaluate import write_json
from edh.predictions.evaluation import score
from edh.predictions.series import series_probability

from .conftest import FakeMatches, make_match, make_opponent, use_history

PAGE = 'Some/Event'
DAY = dt.date(2026, 12, 9)
EVENT = freeze.Event(PAGE, DAY)
NOW = dt.datetime(2026, 12, 8, 23, 59, 59, 999_999, tzinfo=dt.UTC)  # the last moment to freeze
START = dt.datetime(2026, 10, 1, 18, tzinfo=dt.UTC)  # RLCS 2027
PARAMS = {
    'uniform': {},
    'elo': {'k': 24, 'shrink': 0.3, 'offset': 0},
    'glicko2': {'tau': 0.5, 'start_rd': 200, 'shrink': 0.3},
    'bradley_terry': {'half_life': 180, 'l2': 1},
}
IDENTITIES = ('name', 'lineup', 'players')


class FakePlacementClient:
    """Stand-in for LiquipediaClient with only `/placement`."""

    def __init__(self, records=(), error=None):
        self.placements = FakeMatches(list(records), error)


def _placement(name, players='', qualifier='Partner Program', **extra):
    """An LPDB placement record of a team, its roster given as space-separated pages (coach and names added)."""
    pages = players.split()
    roster = {f'p{index}': page for index, page in enumerate(pages, 1)}
    roster |= {f'p{index}dn': page.upper() for index, page in enumerate(pages, 1)} | {'c1': 'Coach', 'p9': ''}
    return {'opponentname': name, 'opponentplayers': roster, 'qualifier': qualifier, **extra}


SLOT = {'opponentname': 'TBD', 'opponentplayers': {}, 'qualifier': '', 'placement': '1'}  # a final place
PLACEMENTS = [
    _placement('Team B', 'b3 b1 b2'),
    SLOT,
    _placement('Team A', 'a1 a2 a3', 'EU Open Qualifier'),
    _placement('Team C', 'a1 b1 x9'),  # a new team: two known players and a newcomer
]


def _history():
    """RLCS 2027: Team A beats Team B 3-1 every week from October 1 to December 10, and as the event starts."""
    starts = [START + dt.timedelta(weeks=week) for week in range(11)] + [dt.datetime(2026, 12, 9, tzinfo=dt.UTC)]
    return [
        make_match(
            make_opponent('Team A', 3, 'a1 a2 a3'),
            make_opponent('Team B', 1, 'b1 b2 b3'),
            match_id=f'm{index:02d}',
            played_at=played_at,
        )
        for index, played_at in enumerate(starts)
    ]


LAST_DAY_BEFORE = (START + dt.timedelta(weeks=9)).date().isoformat()  # December 3


@pytest.fixture
def history(monkeypatch, tmp_path):
    """The small history as the cache and every model and identity tuned, `_data/` in a temporary folder."""
    folder = use_history(monkeypatch, tmp_path, freeze, _history)
    results = [
        {'model': model, 'identity': identity, 'params': params}
        for model, params in PARAMS.items()
        for identity in IDENTITIES
    ]
    content = {'tuning_season': 2026, 'evaluation_season': 2027, 'results': results}
    write_json(content, folder / 'predictions' / '2026-11-09' / 'forecast_params.json')
    return folder


# === Teams ===


def test_event_teams_and_rosters():
    """Test that the teams are the placements with a qualifier, sorted, each with its players' pages sorted."""
    client = FakePlacementClient(PLACEMENTS)
    assert freeze.event_teams(client, PAGE) == {
        'Team A': ('a1', 'a2', 'a3'),
        'Team B': ('b1', 'b2', 'b3'),
        'Team C': ('a1', 'b1', 'x9'),
    }
    assert client.placements.queries == [
        {
            'wiki': 'rocketleague',
            'conditions': '[[pagename::Some/Event]]',
            'query': 'opponentname, opponentplayers, qualifier',
            'order': None,
            'size': 1000,
        }
    ]


def test_event_teams_not_all_known():
    """Test that a slot without its team or roster is an error naming each, sorted."""
    records = [
        *PLACEMENTS,
        _placement('TBD', qualifier='EU Open Qualifier'),
        _placement('', 'x1 x2 x3', qualifier='NA Open Qualifier'),
        _placement(None, 'x1 x2 x3', qualifier='SAM Open Qualifier'),
        _placement('Team Z'),
    ]
    expected = 'EU Open Qualifier winner, NA Open Qualifier winner, SAM Open Qualifier winner, Team Z \\(no roster'
    with pytest.raises(DataSourceError, match=f'Some/Event is known yet: {expected}'):
        freeze.event_teams(FakePlacementClient(records), PAGE)


def test_event_without_teams():
    """Test that a page whose placements are all final places is an error."""
    with pytest.raises(DataSourceError, match='No team on Some/Event yet'):
        freeze.event_teams(FakePlacementClient([SLOT]), PAGE)


def test_event_teams_lpdb_error():
    """Test that an LPDB failure becomes a DataSourceError naming the page and the cause."""
    with pytest.raises(DataSourceError, match=r'LPDB placements of Some/Event unavailable \(rate limited\)'):
        freeze.event_teams(FakePlacementClient(PLACEMENTS, LiquipediaError('rate limited')), PAGE)


def test_event_qualifiers():
    """Test that each named team gets its qualifier, sorted, final places and unnamed slots left out."""
    records = [*PLACEMENTS, _placement('TBD', qualifier='NA Open Qualifier'), _placement(None, 'x1')]
    assert freeze.event_qualifiers(FakePlacementClient(records), PAGE) == {
        'Team A': 'EU Open Qualifier',
        'Team B': 'Partner Program',
        'Team C': 'Partner Program',
    }


def test_event_qualifiers_without_teams():
    """Test that a page with no team is an error, as for the rosters."""
    with pytest.raises(DataSourceError, match='No team on Some/Event yet'):
        freeze.event_qualifiers(FakePlacementClient([SLOT]), PAGE)


# === Freezing ===


def test_freeze_every_pair(history, caplog):
    """Test that every pair is forecast with each model and identity, saved with the event, picks and cold starts."""
    path = history / 'predictions' / 'event' / 'frozen.json'
    content = freeze.freeze(FakePlacementClient(PLACEMENTS), EVENT, path, NOW)
    assert json.loads(path.read_text(encoding='utf-8')) == content
    assert (content['event'], content['forecast_day']) == (PAGE, '2026-12-09')
    assert (content['frozen_at'], content['left_out']) == ('2026-12-08T23:59:59+00:00', [])
    assert content['history_through'] == LAST_DAY_BEFORE  # the matches of the event's days are left out
    assert 'Never seen under their name (cold starts for the name and lineup identities): Team C' in caplog.text
    assert content['picks'][:2] == [
        {'model': 'uniform', 'identity': 'name', 'params': {}},
        {'model': 'uniform', 'identity': 'lineup', 'params': {}},
    ]
    assert len(content['picks']) == 12
    assert [(pair['first'], pair['second']) for pair in content['pairs']] == [
        ('Team A', 'Team B'),
        ('Team A', 'Team C'),
        ('Team B', 'Team C'),
    ]
    first = content['pairs'][0]['game_probability']
    assert first['uniform'] == {'name': 0.5, 'lineup': 0.5, 'players': 0.5}
    assert list(first) == list(PARAMS)
    assert first['elo']['players'] > 0.5  # Team A always won
    team_c = content['teams'][2]
    assert team_c == {
        'team': 'Team C',
        'roster': ['a1', 'b1', 'x9'],
        'never_rated': {'name': ['Team C'], 'lineup': ['Team C'], 'players': ['x9']},
    }
    assert content['teams'][0]['never_rated'] == {'name': [], 'lineup': [], 'players': []}


def test_freeze_known_teams_without_warning(history, caplog):
    """Test that no warning is logged when every team was seen under its name."""
    content = freeze.freeze(FakePlacementClient(PLACEMENTS[:3]), EVENT, history / 'frozen.json', NOW)
    assert [team['team'] for team in content['teams']] == ['Team A', 'Team B']
    assert 'Never seen' not in caplog.text


def test_freeze_leaves_pages_out(history):
    """Test that the matches of the pages left out are not in the history the forecasts learn from."""
    path = history / 'frozen.json'
    content = freeze.freeze(FakePlacementClient(PLACEMENTS[:3]), freeze.Event(PAGE, DAY, ('^Other/',)), path, NOW)
    assert content['left_out'] == ['^Other/']
    with pytest.raises(DataSourceError, match='No match cached before 2026-12-09'):  # every match is on Some/Page
        freeze.freeze(FakePlacementClient(PLACEMENTS), freeze.Event(PAGE, DAY, ('^Some/',)), history / 'x.json', NOW)


def test_freeze_never_overwrites(history):
    """Test that an existing frozen file is an error, left as it was, before anything is asked of LPDB."""
    path = history / 'frozen.json'
    path.write_text('{}', encoding='utf-8')
    client = FakePlacementClient(PLACEMENTS)
    with pytest.raises(ConfigurationError, match='Already frozen') as error:
        freeze.freeze(client, EVENT, path, NOW)
    assert error.value.file_path == str(path)
    assert path.read_text(encoding='utf-8') == '{}'
    assert client.placements.queries == []


def test_freeze_too_late(history):
    """Test that freezing once the event's first day has begun is an error, nothing asked or written."""
    path = history / 'frozen.json'
    client = FakePlacementClient(PLACEMENTS)
    with pytest.raises(ConfigurationError, match='Too late to freeze: the event started on 2026-12-09') as error:
        freeze.freeze(client, EVENT, path, dt.datetime(2026, 12, 9, tzinfo=dt.UTC))
    assert error.value.file_path == str(path)
    assert not path.exists()
    assert client.placements.queries == []


def test_freeze_now_by_default(history):
    """Test that the freeze's time is the current one when not given (too late for an event already started)."""
    event = freeze.Event(PAGE, dt.datetime.now(dt.UTC).date())
    with pytest.raises(ConfigurationError, match='Too late'):
        freeze.freeze(FakePlacementClient(PLACEMENTS), event, history / 'frozen.json')


def test_freeze_without_history_before_the_event(history):
    """Test that a history without any match before the event's day is an error pointing to the update."""
    path = history / 'frozen.json'
    with pytest.raises(
        DataSourceError, match=r'No match cached before 2026-10-01: run `python -m edh.predictions.run`'
    ):
        freeze.freeze(
            FakePlacementClient(PLACEMENTS), freeze.Event(PAGE, START.date()), path, NOW - dt.timedelta(days=90)
        )
    assert not path.exists()


# === Reading a frozen file ===

FROZEN = {
    'picks': [
        {'model': 'elo', 'identity': 'players', 'params': {'k': 20}},
        {'model': 'uniform', 'identity': 'name', 'params': {}},
    ],
    'pairs': [{'first': 'A', 'second': 'B', 'game_probability': {'elo': {'players': 0.75}, 'uniform': {'name': 0.5}}}],
}


def _tuning(elo_params, elo_loss):
    """A saved tuning: Elo on players with its params and tuning log loss, uniform on names."""
    return {
        'results': [
            {'model': 'elo', 'identity': 'players', 'params': elo_params, 'tuning': {'log_loss': elo_loss}},
            {'model': 'uniform', 'identity': 'name', 'params': {}, 'tuning': {'log_loss': 0.6931}},
        ]
    }


def test_game_chances():
    """Test that both orders of a pair get their chance, for the model and identity asked."""
    assert freeze.game_chances(FROZEN, 'elo', 'players') == {('A', 'B'): 0.75, ('B', 'A'): 0.25}


def test_game_chances_unknown_pick():
    """Test that a model and identity the file doesn't hold is an error naming them."""
    with pytest.raises(DataSourceError, match='no elo / name forecast'):
        freeze.game_chances(FROZEN, 'elo', 'name')


def test_best_pick_from_the_matching_tuning():
    """Test that the lowest tuning log loss is read from the tuning whose picks are the frozen ones."""
    tunings = [_tuning({'k': 30}, 0.9), _tuning({'k': 20}, 0.48)]  # the first one tuned other params
    assert freeze.best_pick(FROZEN, tunings) == ('elo', 'players')
    worse = _tuning({'k': 20}, 0.8)
    assert freeze.best_pick(FROZEN, [worse]) == ('uniform', 'name')
    blended = worse | {'blends': [{'model': 'blend', 'identity': 'players', 'tuning': {'log_loss': 0.47}}]}
    assert freeze.best_pick(FROZEN, [blended]) == ('blend', 'players')


BLENDED_FROZEN = {
    'picks': [{'model': model, 'identity': 'players', 'params': {}} for model in ('elo', 'glicko2', 'bradley_terry')],
    'pairs': [
        {
            'first': 'A',
            'second': 'B',
            'game_probability': {
                'elo': {'players': 0.8},
                'glicko2': {'players': 0.5},
                'bradley_terry': {'players': 0.2},
            },
        }
    ],
}


WEIGHTS = {'elo': 0.5, 'glicko2': 0.5, 'bradley_terry': 0}  # Elo and Glicko-2 alone


def test_blend_weights_of_the_frozen_tuning():
    """Test that the weights come from the first tuning holding the frozen picks, by blended identity."""
    other = {'results': [{'model': 'elo', 'identity': 'players', 'params': {'k': 1}}], 'blends': []}
    blended = {'results': BLENDED_FROZEN['picks'], 'blends': [{'identity': 'players', 'params': WEIGHTS}]}
    later = blended | {'blends': []}
    assert freeze.blend_weights(BLENDED_FROZEN, [other, blended, later]) == {'players': WEIGHTS}


@pytest.mark.parametrize('tunings', [[], [{'results': BLENDED_FROZEN['picks']}]])
def test_blend_weights_without_blends(tunings):
    """Test that no tuning holding the frozen picks, or one saved without blends, gives no weights."""
    assert freeze.blend_weights(BLENDED_FROZEN, tunings) == {}


def test_blend_chances():
    """Test that both orders of a pair get the blend of its frozen chances."""
    chances = freeze.blend_chances(BLENDED_FROZEN, 'players', WEIGHTS)
    assert chances == {('A', 'B'): pytest.approx(2 / 3), ('B', 'A'): pytest.approx(1 / 3)}  # sqrt(4) / (1 + sqrt(4))


def test_best_pick_without_matching_tuning():
    """Test that no tuning holding the frozen picks is an error asking for the model."""
    with pytest.raises(DataSourceError, match='pass the model and identity'):
        freeze.best_pick(FROZEN, [_tuning({'k': 30}, 0.4)])


def test_rename():
    """Test that renamed teams take their current name in the teams and pairs, the rest and the input unchanged."""
    frozen = {
        'event': PAGE,
        'teams': [{'team': 'A', 'roster': ['a1']}, {'team': 'B', 'roster': ['b1']}],
        'pairs': [{'first': 'A', 'second': 'B', 'game_probability': {}}, {'first': 'B', 'second': 'A'}],
    }
    assert freeze.rename(frozen, {'A': 'Z'}) == {
        'event': PAGE,
        'teams': [{'team': 'Z', 'roster': ['a1']}, {'team': 'B', 'roster': ['b1']}],
        'pairs': [{'first': 'Z', 'second': 'B', 'game_probability': {}}, {'first': 'B', 'second': 'Z'}],
    }
    assert frozen['teams'][0]['team'] == 'A'


# === Scoring a frozen file ===

GAME_CHANCES = {('A', 'B'): 0.6, ('B', 'A'): 0.4, ('C', 'A'): 0.3, ('A', 'C'): 0.7, ('C', 'D'): 0.5, ('D', 'C'): 0.5}
PLAYED = {
    'M1': Result(('A', 'B'), 'A', ('4', '2')),  # a best of 7
    'M2': Result(('C', 'A'), 'C', ('3', '2')),  # a best of 5, the second team's chance stored as the first's
    'M3': Result(('C', 'D'), 'D', ('1', '3')),
    'M4': Result(('B', 'D'), 'B', ('W', 'FF')),  # a walkover, left out
}


def _played_series():
    """The played series of `PLAYED` with their frozen forecasts."""
    return freeze.frozen_series(GAME_CHANCES, PLAYED)


def test_frozen_series():
    """Test that each series decided on games gets its frozen chance and the series chance of its length."""
    assert _played_series() == [
        freeze.FrozenSeries('M1', ('A', 'B'), 0.6, series_probability(0.6, 4), (4, 2)),
        freeze.FrozenSeries('M2', ('C', 'A'), 0.3, series_probability(0.3, 3), (3, 2)),
        freeze.FrozenSeries('M3', ('C', 'D'), 0.5, 0.5, (1, 3)),
    ]
    assert [series.first_won for series in _played_series()] == [True, True, False]


def test_frozen_series_unknown_pair():
    """Test that a series between teams with no frozen pair is an error naming them."""
    with pytest.raises(DataSourceError, match=r'no pair for: A vs E, E vs F$'):
        freeze.frozen_series(
            GAME_CHANCES,
            {
                **PLAYED,
                'M5': Result(('E', 'F'), 'E', ('3', '0')),
                'M6': Result(('A', 'E'), 'A', ('3', '0')),
                'M7': Result(('E', 'F'), 'F', ('2', '3')),  # named once
            },
        )


def test_pool_scores():
    """Test that series are scored overall and by how many of their teams are in the pool, empty groups left out."""
    m1, m2, m3 = _played_series()
    outside, across, _ = POOL_GROUPS
    assert freeze.pool_scores([m1, m2, m3], {'A'}) == {
        'all': score([m1, m2, m3]),
        across: score([m1, m2]),
        outside: score([m3]),
    }


def test_pool_scores_inside_the_pool():
    """Test that a series between two pool teams is scored inside the pool."""
    m1, m2, m3 = _played_series()
    _, across, inside = POOL_GROUPS
    assert freeze.pool_scores([m1, m2, m3], {'A', 'C', 'D'}) == {
        'all': score([m1, m2, m3]),
        across: score([m1]),
        inside: score([m2, m3]),
    }


def test_pool_lift():
    """Test that the pool's series won across are compared with its chances, whichever slot its team was in."""
    lift = freeze.pool_lift(_played_series(), {'A'})
    expected = series_probability(0.6, 4) + 1 - series_probability(0.3, 3)
    assert (lift.series, round(lift.expected, 12), lift.won) == (2, round(expected, 12), 1)


def test_pool_lift_without_series_across():
    """Test that a pool that met no other team has nothing to compare."""
    assert freeze.pool_lift(_played_series(), set()) == freeze.Lift(0, 0, 0)
