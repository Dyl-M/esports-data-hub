"""Tests for edh/scenarios/run.py - command line entry point."""

# Standard library
import io
import json
import logging
import shutil
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

# Third-party
import pytest

# Local
from edh.exceptions import ConfigurationError, VisualError
from edh.scenarios import run
from edh.scenarios.models import EventInfo, Odds
from edh.scenarios.outcomes import reachable_scores
from edh.scenarios.report import read_outlook, write_outlook
from edh.scenarios.sources import CsvSource, LiquipediaSource, write_event
from edh.visuals.models import Logos

from ..conftest import CDF_DAY2_CSV, make_series, module_exit_code

NEO = EventInfo(organizers=('NEO',))

LEAGUE = {
    'name': 'Test League',
    'wiki': 'rocketleague',
    'pagename': 'Test/League',
    'best_of': 5,
    'tiebreakers': ['matchscore', 'gamediff'],
    'qualification': {'Top': [1, 1]},
}


class StaticSource:
    """Result source serving a fixed list of series and event details, standing in for Liquipedia."""

    def __init__(self, series, event=NEO):
        """Serve `series` and `event`; each request is recorded in `requests` as `(method, league)`."""
        self.series = series
        self.event = event
        self.requests = []

    def fetch(self, config):
        """Return the stored series."""
        return self._serve('fetch', config, self.series)

    def fetch_event(self, config):
        """Return the stored event details."""
        return self._serve('fetch_event', config, self.event)

    def _serve(self, method, config, value):
        """Record the request, then return `value`."""
        self.requests.append((method, config))
        return value


class CardRecorder:
    """Stands in for `export_cards`, recording its calls instead of starting a browser."""

    def __init__(self, error=None):
        """Start with no call; raise `error` on every call when set."""
        self.calls = []
        self.error = error

    def __call__(self, report, config, event, folder, *, as_of):
        """Record the call, then fail with the error or return the paths a real export would write."""
        self.calls.append({'report': report, 'config': config, 'event': event, 'folder': folder, 'as_of': as_of})
        if self.error:
            raise self.error
        return [folder / 'card_portrait.png']


@pytest.fixture
def league_folder(data_dir):
    """Create a test league with the CDF snapshot as its results."""
    folder = data_dir / 'test_league'
    folder.mkdir()
    (folder / 'league.json').write_text(json.dumps(LEAGUE), encoding='utf-8')
    shutil.copy(CDF_DAY2_CSV, folder / 'results.csv')
    return folder


def run_folder(league_folder, method='montecarlo', day=None, odds='uniform'):
    """Outlook folder of a run of `method` with `odds` on `day` (today by default)."""
    return league_folder / 'outlook' / (day or date.today()).isoformat() / method / odds


def test_parse_args_defaults():
    """Test the default command line options."""
    args = run.parse_args(['cdf_slash_2026'])
    assert (args.leagues, args.source, args.method, args.seed) == (['cdf_slash_2026'], 'liquipedia', 'auto', None)
    assert args.workers is None
    assert run.parse_args(['cdf_slash_2026', '--workers', '4']).workers == 4


def test_main_csv_source(league_folder):
    """Test a full Monte Carlo run from the CSV snapshot: table printed, outlook saved, results untouched."""
    before = (league_folder / 'results.csv').read_text(encoding='utf-8')
    out = io.StringIO()  # rather than capsys, whose `CaptureResult` PyCharm types as `str | bytes`
    with redirect_stdout(out):
        assert run.main(['test_league', '--source', 'csv', '--samples', '200', '--seed', '3']) == 0
    assert 'Test League: 23 series left, 200 scenarios' in out.getvalue()
    assert (run_folder(league_folder) / 'outlook.csv').is_file()
    assert (run_folder(league_folder) / 'outlook.json').is_file()
    assert (league_folder / 'results.csv').read_text(encoding='utf-8') == before


def test_main_liquipedia_source_saves_snapshot(league_folder, monkeypatch):
    """Test that fetched Liquipedia results and event details are saved as snapshots, and no card is rendered."""
    fetched = [make_series(1, 'A', 'B', 3, 0), make_series(2, 'A', 'B')]
    source = StaticSource(fetched)
    recorder = CardRecorder()
    monkeypatch.setattr(run, 'build_source', lambda name: source)
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league']) == 0
    league = run.load_league('test_league')
    assert sorted(source.requests) == [('fetch', league), ('fetch_event', league)]
    assert CsvSource().fetch(league) == fetched
    assert CsvSource.fetch_event(league) == NEO
    assert not recorder.calls


def test_main_dates_the_run_by_the_last_finished_series(league_folder, monkeypatch):
    """Test that the card and the outlook folder are dated by the last day a series finished, not the run's day."""
    day_1, day_2, day_3 = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)
    fetched = [
        make_series(1, 'A', 'B', 3, 0, played_on=day_1),
        make_series(2, 'A', 'B', 3, 1, played_on=day_2),
        make_series(3, 'A', 'B', 1, 0, finished=False, played_on=day_3),  # in progress: not counted
    ]
    recorder = CardRecorder()
    monkeypatch.setattr(run, 'build_source', lambda name: StaticSource(fetched))
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--visual']) == 0
    assert (recorder.calls[0]['as_of'], recorder.calls[0]['folder']) == (
        day_2,
        run_folder(league_folder, 'exhaustive', day_2),
    )
    assert (run_folder(league_folder, 'exhaustive', day_2) / 'outlook.json').is_file()
    assert run.main(['test_league', '--visual-only']) == 0
    assert recorder.calls[1]['as_of'] == day_2


@pytest.mark.parametrize(
    ('series', 'day'),
    [
        (
            [make_series(1, 'A', 'B', 3, 0, played_on=date(2026, 11, 3)), make_series(1, 'A', 'B', 3, 0)],
            date(2026, 11, 3),
        ),
        ([make_series(1, 'A', 'B', played_on=date(2026, 11, 3))], date.today()),  # nothing finished yet
        ([make_series(1, 'A', 'B', 3, 0)], date.today()),  # snapshot without days
    ],
)
def test_league_day(series, day, caplog):
    """Test the day results are as of: the latest finished series' day, today (with a warning) when none is known."""
    assert run.league_day(series) == day
    assert ('results dated today' in caplog.text) == (day == date.today())


def test_parse_args_visual_options_are_exclusive():
    """Test that --visual and --visual-only cannot be combined."""
    assert run.parse_args(['x', '--visual']).visual
    assert run.parse_args(['x', '--visual-only']).visual_only
    err = io.StringIO()
    with redirect_stderr(err), pytest.raises(SystemExit):
        run.parse_args(['x', '--visual', '--visual-only'])
    assert 'not allowed with' in err.getvalue()


def test_main_visual_renders_the_evaluated_report(league_folder, monkeypatch):
    """Test that --visual renders the card from the fresh report, dated today, into the run's outlook folder."""
    recorder = CardRecorder()
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--seed', '1', '--visual']) == 0
    assert len(recorder.calls) == 1
    call = recorder.calls[0]
    assert (call['folder'], call['as_of']) == (run_folder(league_folder), date.today())
    assert call['report'] == read_outlook(run_folder(league_folder) / 'outlook.json')
    assert call['event'] == EventInfo()  # csv source without an event snapshot


def test_main_visual_only_uses_saved_outlook(league_folder, monkeypatch):
    """Test that --visual-only reads the saved outlook and event snapshot, without fetching results."""
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--seed', '1']) == 0
    write_event(NEO, league_folder / 'event.json')
    (league_folder / 'results.csv').unlink()  # would fail any fetch
    recorder = CardRecorder()
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--visual-only']) == 0
    assert len(recorder.calls) == 1
    call = recorder.calls[0]
    assert call['event'] == NEO
    assert call['report'].scenarios == 100
    assert call['as_of'] == date.today()
    assert call['folder'] == run_folder(league_folder)


def test_main_keeps_each_method_and_day(league_folder, monkeypatch):
    """Test that runs of other methods and days are kept, and --visual-only picks the latest (of --method)."""
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--seed', '1']) == 0
    report = read_outlook(run_folder(league_folder) / 'outlook.json')
    yesterday = date.today() - timedelta(days=1)
    write_outlook(report, run_folder(league_folder, day=yesterday))
    write_outlook(replace(report, method='exhaustive'), run_folder(league_folder, 'exhaustive', yesterday))
    notes = league_folder / 'outlook' / 'notes' / 'montecarlo' / 'uniform'
    write_outlook(report, notes)  # not a run folder (no day): ignored
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--seed', '2']) == 0
    assert read_outlook(run_folder(league_folder, day=yesterday) / 'outlook.json') == report  # not overwritten
    recorder = CardRecorder()
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--visual-only']) == 0
    assert run.main(['test_league', '--visual-only', '--method', 'exhaustive']) == 0
    assert len(recorder.calls) == 2
    latest, exhaustive = recorder.calls[0], recorder.calls[1]
    assert (latest['folder'], latest['as_of'], latest['report'].method) == (
        run_folder(league_folder),
        date.today(),
        'montecarlo',
    )
    assert (exhaustive['folder'], exhaustive['as_of']) == (
        run_folder(league_folder, 'exhaustive', yesterday),
        yesterday,
    )
    assert run.main(['test_league', '--visual-only', '--method', 'winnersfirst']) == 1  # never saved


def test_main_liquipedia_source_downloads_logos(league_folder, monkeypatch):
    """Test that a Liquipedia run downloads the event's logos and that the card receives them."""
    event = EventInfo(organizers=('NEO',), logo_url='https://x/cup.png')
    downloads = []

    def download(event_url, team_urls, folder):
        """Stand in for download_logos: write the logo and its manifest as a real download would."""
        downloads.append((event_url, team_urls, folder))
        folder.mkdir()
        (folder / 'event.png').write_bytes(b'cup')
        manifest = {'event': {'url': event_url, 'file': 'event.png'}, 'teams': {}}
        (folder / 'logos.json').write_text(json.dumps(manifest), encoding='utf-8')

    recorder = CardRecorder()
    monkeypatch.setattr(run, 'build_source', lambda name: StaticSource([make_series(1, 'A', 'B')], event))
    monkeypatch.setattr(run, 'download_logos', download)
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--visual']) == 0
    assert downloads == [('https://x/cup.png', {}, league_folder / 'logos')]
    assert recorder.calls[0]['event'].logos == Logos(event=league_folder / 'logos' / 'event.png')
    assert CsvSource.fetch_event(run.load_league('test_league')) == NEO  # addresses are not saved in event.json


def test_main_visual_only_without_outlook(league_folder):
    """Test that --visual-only fails cleanly when the league was never evaluated."""
    assert run.main(['test_league', '--visual-only']) == 1


def test_main_visual_error_exits_with_code_1(league_folder, monkeypatch):
    """Test that a rendering failure exits with code 1 after the outlook is saved."""
    recorder = CardRecorder(error=VisualError('no browser'))
    monkeypatch.setattr(run, 'export_cards', recorder)
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--visual']) == 1
    assert len(recorder.calls) == 1
    assert (run_folder(league_folder) / 'outlook.json').is_file()


@pytest.mark.parametrize(
    'argv',
    [['absent'], ['test_league', '--source', 'csv', '--method', 'exhaustive'], ['test_league', '--samples', '0']],
)
def test_main_errors(league_folder, argv, monkeypatch):
    """Test that configuration, source and evaluation errors exit with code 1."""
    monkeypatch.setattr(run, 'build_source', lambda name: CsvSource(league_folder / 'results.csv'))
    assert run.main(argv) == 1


# === several leagues ===


@pytest.fixture
def three_leagues(data_dir):
    """Create the leagues `rlcs_a`, `rlcs_b` and `other`, each with the CDF snapshot, plus a folder without league."""
    for slug in ('rlcs_a', 'rlcs_b', 'other'):
        folder = data_dir / slug
        folder.mkdir()
        (folder / 'league.json').write_text(json.dumps(LEAGUE | {'name': slug}), encoding='utf-8')
        shutil.copy(CDF_DAY2_CSV, folder / 'results.csv')
    (data_dir / 'rlcs_notes').mkdir()  # matches the pattern, but holds no league.json
    return data_dir


def test_parse_args_several_leagues():
    """Test that several leagues (or patterns) can be named."""
    assert run.parse_args(['a', 'b*', '--visual']).leagues == ['a', 'b*']


@pytest.mark.parametrize(
    ('names', 'leagues'),
    [
        (['other'], ['other']),
        (['rlcs_*'], ['rlcs_a', 'rlcs_b']),
        (['other', 'rlcs_?'], ['other', 'rlcs_a', 'rlcs_b']),
        (['rlcs_b', 'rlcs_*'], ['rlcs_b', 'rlcs_a']),
        (['rlcs_[a]'], ['rlcs_a']),
        (['absent'], ['absent']),
    ],
)
def test_resolve_leagues(three_leagues, names, leagues):
    """Test that patterns match league folders only, in order and without duplicates; plain names are kept."""
    assert run.resolve_leagues(names) == leagues


def test_resolve_leagues_pattern_without_match(three_leagues):
    """Test that a pattern matching no league is an error."""
    with pytest.raises(ConfigurationError, match="No league matches 'nope_\\*'"):
        run.resolve_leagues(['nope_*'])


def test_main_runs_every_league(three_leagues, caplog):
    """Test that a pattern runs each league, the summary counting them."""
    caplog.set_level(logging.INFO)
    assert run.main(['rlcs_*', '--source', 'csv', '--samples', '100', '--seed', '1']) == 0
    for slug in ('rlcs_a', 'rlcs_b'):
        assert (run_folder(three_leagues / slug) / 'outlook.json').is_file()
    assert not (three_leagues / 'other' / 'outlook').exists()
    assert '2 of 2 leagues ran' in caplog.text


def test_main_continues_after_a_failed_league(three_leagues, caplog):
    """Test that a failing league is logged with its name, the next one still runs, and the exit code is 1."""
    caplog.set_level(logging.INFO)
    assert run.main(['absent', 'other', '--source', 'csv', '--samples', '100', '--seed', '1']) == 1
    assert (run_folder(three_leagues / 'other') / 'outlook.json').is_file()
    assert 'absent: League file not found' in caplog.text
    assert '1 of 2 leagues ran; failed: absent' in caplog.text


def test_main_single_league_has_no_summary(league_folder, caplog):
    """Test that a run of one league logs no "N of M leagues ran" summary."""
    caplog.set_level(logging.INFO)
    assert run.main(['test_league', '--source', 'csv', '--samples', '100', '--seed', '1']) == 0
    assert 'leagues ran' not in caplog.text


@pytest.mark.parametrize(
    ('method', 'message'),
    [
        ('auto', 'No saved uniform outlook for test_league'),
        ('exhaustive', 'No saved exhaustive uniform outlook for test_league'),
    ],
)
def test_main_visual_only_without_saved_outlook(league_folder, caplog, method, message):
    """Test that --visual-only without a saved outlook fails, naming the method asked for unless auto."""
    assert run.main(['test_league', '--visual-only', '--method', method]) == 1
    assert message in caplog.text


# === odds ===


@pytest.mark.parametrize(
    ('argv', 'label'),
    [
        ([], 'uniform'),
        (['--odds', 'model'], 'blend_players'),
        (['--odds', 'model', '--model', 'elo', '--identity', 'name'], 'elo_name'),
    ],
)
def test_parse_args_odds(argv, label):
    """Test that model odds default to the blend on players, and how outlooks label the odds."""
    assert run.args_odds_label(run.parse_args(['x', *argv])) == label


@pytest.mark.parametrize('option', [['--model', 'elo'], ['--identity', 'name']])
def test_parse_args_model_needs_model_odds(option):
    """Test that a model or identity given with uniform odds is a usage error."""
    err = io.StringIO()
    with redirect_stderr(err), pytest.raises(SystemExit):
        run.parse_args(['x', *option])
    assert '--model and --identity need --odds model' in err.getvalue()


def test_main_model_odds(three_leagues, monkeypatch):
    """Test that model odds read the history once per run, up to noon UTC the day after each league's last result."""
    loads, built = [], []

    def load():
        """Stand in for load_history, counting the reads."""
        loads.append(True)
        return 'history'

    def build(history, model, identity, when, config):
        """Stand in for model_odds: equally likely scores, the call recorded."""
        built.append((history, model, identity, when, config.wins_needed))

        def chances(series):
            """Every reachable score equally likely."""
            scores = reachable_scores(series, config.wins_needed)
            return dict.fromkeys(scores, 1 / len(scores))

        return Odds(f'{model}_{identity}', chances)

    monkeypatch.setattr(run, 'load_history', load)
    monkeypatch.setattr(run, 'model_odds', build)
    argv = ['rlcs_*', '--source', 'csv', '--samples', '100', '--seed', '1', '--odds', 'model', '--model', 'elo']
    assert run.main(argv) == 0
    assert len(loads) == 1
    saved = sorted((three_leagues / 'rlcs_a' / 'outlook').glob('*/montecarlo/elo_players/outlook.json'))
    assert len(saved) == 1
    day = date.fromisoformat(saved[0].parent.parent.parent.name)
    assert read_outlook(saved[0]).odds == 'elo_players'
    when = datetime.combine(day + timedelta(days=1), time(12), UTC)
    assert built == [('history', 'elo', 'players', when, 3)] * 2


def test_help_describes_the_tool():
    """Test that --help shows the first line of the module docstring as the description."""
    out = io.StringIO()
    with redirect_stdout(out), pytest.raises(SystemExit):
        run.parse_args(['--help'])
    assert 'Evaluate the league play scenarios' in out.getvalue()


def test_main_pattern_without_match(three_leagues):
    """Test that a pattern matching nothing exits with code 1 before running anything."""
    assert run.main(['nope_*', 'other', '--source', 'csv', '--samples', '100']) == 1
    assert not (three_leagues / 'other' / 'outlook').exists()


def test_build_source_csv(league_folder):
    """Test that the csv source reads the league's own results snapshot."""
    league = run.load_league('test_league')
    source = run.build_source('csv')
    assert isinstance(source, CsvSource)
    assert source.fetch(league) == CsvSource(league_folder / 'results.csv').fetch(league)


def test_build_source_liquipedia():
    """Test that the default source is Liquipedia."""
    assert isinstance(run.build_source('liquipedia'), LiquipediaSource)


def test_module_entry_point(league_folder, monkeypatch):
    """Test that `python -m edh.scenarios.run` exits with main's code (1 for an unknown league)."""
    assert module_exit_code(monkeypatch, 'edh.scenarios.run', ['absent']) == 1
