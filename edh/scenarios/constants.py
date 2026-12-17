"""Constants for league play scenarios."""

# Local

# === Methods ===

METHOD_AUTO = 'auto'  # exhaustive when the scenario count allows it, then winners-first, then Monte Carlo
METHOD_EXHAUSTIVE = 'exhaustive'
METHOD_WINNERS_FIRST = 'winnersfirst'  # exact: series winners enumerated, margins only for teams tied on wins
METHOD_MONTE_CARLO = 'montecarlo'
METHODS = (METHOD_AUTO, METHOD_EXHAUSTIVE, METHOD_WINNERS_FIRST, METHOD_MONTE_CARLO)
EXACT_METHODS = frozenset({METHOD_EXHAUSTIVE, METHOD_WINNERS_FIRST})

MAX_EXHAUSTIVE_SCENARIOS = 1_000_000  # above this, 'auto' tries winners-first
# 2^15: above this, 'auto' falls back to Monte Carlo. Time is driven by large ties on wins, whose margins are still
# enumerated, so it depends on the standings: CDF Slash at 15 left (Nov 2026) took ~4 min on 16 cores, while random
# standings allowing many 6-way ties already took ~5 min single-core at 13 left
MAX_WINNER_COMBINATIONS = 32_768
DEFAULT_SAMPLES = 100_000  # Monte Carlo sample count
SAMPLE_BATCH = 10_000  # Monte Carlo samples per chunk (one numpy draw each, bounds memory)
PARALLEL_CHUNKS = 64  # exact enumerations are cut into at least this many chunks (when the league allows it)
PARALLEL_MIN_WORK = 50_000  # below this many scenarios / samples, evaluate in-process (starting workers costs ~1 s)
PARALLEL_WINNERS_COST = 200  # a winner combination weighs about this many scenarios against PARALLEL_MIN_WORK
PROJECTION_DIGITS = 12  # shares equal to this many decimals tie when projecting ranks (float sums differ per method)

# === Odds ===

ODDS_UNIFORM = 'uniform'  # every reachable final score of a remaining series equally likely
ODDS_MODEL = 'model'  # final scores weighted by a rating model's per-game chances (`odds.py`)
ODDS = (ODDS_UNIFORM, ODDS_MODEL)
ODDS_TOLERANCE = 1e-9  # a series' score probabilities must add up to 1 within this
# Model odds learn from the history before this hour (UTC) on the day after the league's last result: the league day
# is local, and noon UTC ends it in every timezone from UTC-12 on
MODEL_CUTOFF_HOUR = 12

# === Tiebreakers ===
# Identifiers follow Liquipedia's GroupStandings `tiebreakers` parameter (Module:Standings/Tiebreaker).

CONTEXT_FULL = 'full'  # computed over every series of the league
CONTEXT_MINI_LEAGUE = 'ml'  # computed over the series played between the tied teams only
CONTEXTS = (CONTEXT_FULL, CONTEXT_MINI_LEAGUE)

TIEBREAKER_MANUAL = 'manual'  # tiebreak points set by hand by the organizer (league.json `manual_tiebreakers`)
MATCH_TIEBREAKERS = frozenset({'matchscore', 'matchdiff', 'matchwins'})
GAME_TIEBREAKERS = frozenset({'gamediff', 'gamescore', 'gamewins'})
ROUND_TIEBREAKERS = frozenset({'rounddiff', 'roundwins'})  # rounds = goals in Rocket League
TIEBREAKERS = MATCH_TIEBREAKERS | GAME_TIEBREAKERS | ROUND_TIEBREAKERS | {TIEBREAKER_MANUAL}
MARGIN_FREE_TIEBREAKERS = MATCH_TIEBREAKERS | {TIEBREAKER_MANUAL}  # set by series winners only (winners-first)
TIEBREAKER_DISQUALIFIED = 'disqualified'  # always applied first by Liquipedia; no disqualifications are modelled

# === Sources ===

SOURCE_LIQUIPEDIA = 'liquipedia'
SOURCE_CSV = 'csv'
SOURCES = (SOURCE_LIQUIPEDIA, SOURCE_CSV)

LPDB_PAGE_SIZE = 100

# === Files ===

LEAGUE_JSON = 'league.json'  # league format, in _data/<league>/
RESULTS_CSV = 'results.csv'  # results snapshot (offline source)
EVENT_JSON = 'event.json'  # event details snapshot (organizers), rewritten by each Liquipedia run
OUTLOOK_DIR = 'outlook'  # computed per-team outlook, in _data/<league>/outlook/ (gitignored)
OUTLOOK_CSV = 'outlook.csv'
OUTLOOK_JSON = 'outlook.json'

RESULTS_COLUMNS = ('round', 'team_1', 'team_2', 'score_1', 'score_2', 'finished', 'goals', 'date')
RESULTS_OPTIONAL_COLUMNS = frozenset({'date'})  # snapshots written before the column existed still read
NO_GOALS = '-'  # `goals` cell of a series known to have no goals (a walkover); empty means unknown
LOGOS_DIR = 'logos'  # downloaded logos, in _data/<league>/logos/ (gitignored, like outlook/)
