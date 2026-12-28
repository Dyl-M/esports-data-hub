"""Constants for rating predictions."""

# Standard library
import datetime as dt
import re

# === History scope ===

WIKI = 'rocketleague'
# RLCS 2024 warms the ratings up, RLCS 2025 tunes them (with a season boundary inside), RLCS 2026 evaluates them
HISTORY_START = dt.date(2023, 9, 1)
HISTORY_TIERS = ('1', '2', '3')  # Liquipedia tiers kept (`liquipediatier`): S, A and B-Tier
TEAM_MODE = '3v3'  # match `mode` of team play; 1v1 / 2v2 events are cached but not read
REFETCH_DAYS = 30  # an update fetches again the days before the last one synced: results get edited or entered late

# === LPDB queries ===

# Fields kept per match (the `query=` allowlist); per-game and per-player details are nested in the last two
MATCH_FIELDS = (
    'match2id',
    'pagename',
    'date',
    'dateexact',
    'finished',
    'status',
    'winner',
    'walkover',
    'resulttype',
    'bestof',
    'mode',
    'type',
    'tournament',
    'parent',
    'liquipediatier',
    'liquipediatiertype',
    'extradata',
    'match2opponents',
    'match2games',
)
MATCH_ORDER = 'date ASC'
HISTORY_MAX_RETRIES = 6  # LPDB rate-limits bulk reads after a few pages: wait and retry rather than stop
HISTORY_RETRY_BACKOFF = 5.0  # seconds, doubled per retry (liquipydia caps one wait at 60 s)

# === Cache ===

PAGES_FOLDER = 'pages'  # one JSON file per tournament page
MANIFEST_FILE = 'manifest.json'  # scope and last synced day
PAGE_FILE_SUFFIX = '.json'

# === Match parsing ===

LAN_TYPE = 'Offline'  # match `type` of a LAN match (online ones are `Online`)
NATIONAL_ICON_PREFIX = 'Flag of '  # national teams take a flag as their team icon (`Flag of France 4 by 3.png`)

# === Lineup identity ===

CORE_PLAYERS = 2  # players kept together for a roster to carry a lineup on (2 of 3 in Rocket League)
CARRYOVER_DAYS = 120  # a new lineup inherits only from a lineup that played this recently
CARRYOVER = dt.timedelta(days=CARRYOVER_DAYS)
COLLEGE_PAGE_ROOTS = ('Collegiate_Rocket_League',)  # first part of the pages of college events
KIND_CLUB, KIND_NATIONAL, KIND_COLLEGE = 'club', 'national', 'college'
TEAM_KINDS = (KIND_CLUB, KIND_NATIONAL, KIND_COLLEGE)
# First day of each RLCS season: the day after the previous World Championship final, so off-season events (where new
# rosters form) count in the coming season; days before the first one belong to the season before it
SEASON_STARTS = (
    (2024, dt.date(2023, 8, 14)),
    (2025, dt.date(2024, 9, 16)),
    (2026, dt.date(2025, 9, 13)),
    (2027, dt.date(2026, 9, 21)),
)
SEASON_FIRST_DAYS = tuple(start for _, start in SEASON_STARTS)

# === Ratings ===

ELO_MEAN = 1500.0  # rating of an average side
ELO_SCALE = 400.0  # rating gap giving 10:1 odds per game
GLICKO2_SCALE = 173.7178  # Glicko-2 rating points per internal unit (400 / ln 10)
GLICKO2_VOLATILITY = 0.06  # starting volatility (Glickman's suggestion)
GLICKO2_TOLERANCE = 1e-6  # convergence of the volatility iteration
QUALIFIER_TIER_TYPE = 'Qualifier'  # tier type of qualifiers: the Kick-Off Opens and the Last Chance Qualifiers
BT_ITERATIONS = 5  # majorize-minimize steps per Bradley-Terry refit, warm-started from the previous day's fit
SECONDS_PER_DAY = 86_400

# === Evaluation ===

TUNING_SEASON = 2025  # hyperparameters are picked on this season's predictions
EVALUATION_SEASON = 2026  # then this season is scored once
EXPERIENCED_MATCHES = 10  # a match is "experienced" when both lineups played at least this many matches before it
PROBABILITY_FLOOR = 1e-6  # predictions are clipped to [floor, 1 - floor] in log losses
CALIBRATION_BINS = 10
GROUP_ALL, GROUP_TIER = 'all', 'tier {}'  # scores per group in the report: all series, each Liquipedia tier
GROUP_EXPERIENCED, GROUP_INEXPERIENCED = 'experienced', 'inexperienced'  # both lineups with EXPERIENCED_MATCHES, or not
GROUP_CROSS_REGION = 'cross-region'  # both sides' RLCS regions known and different
GROUP_FROM_LCQ = 'from last-chance qualifier'  # a side whose latest regional RLCS event was a last-chance qualifier
# A frozen file's series by how many of its two teams are in a pool (`freeze.pool_scores`), indexed by that count
POOL_GROUPS = ('outside the pool', 'across', 'inside the pool')

# === Pools ===

RLCS_ROOT = 'Rocket_League_Championship_Series/'  # RLCS pages: the region, when there is one, is a segment of the name
RLCS_REGIONS = (  # page segment of each RLCS region
    'Europe',
    'North_America',
    'South_America',
    'Middle_East_and_North_Africa',
    'Oceania',
    'Asia-Pacific',
    'Sub-Saharan_Africa',
)
# Regional events whose field leaves out the region's best teams (already qualified or invited), the user's account:
# the Worlds Last Chance Qualifiers, and the Club Championship's Opens
LCQ_PAGE_PATTERNS = (r'/Last_Chance_Qualifier/', r'/Club_Championship/\d+/Kick-Off/')
REPORT_DIGITS = 4  # decimals of the calibration table
IDENTITY_NAME, IDENTITY_LINEUP, IDENTITY_PLAYERS = 'name', 'lineup', 'players'
IDENTITIES = (IDENTITY_NAME, IDENTITY_LINEUP, IDENTITY_PLAYERS)
MODEL_UNIFORM, MODEL_ELO, MODEL_GLICKO2, MODEL_BRADLEY_TERRY = 'uniform', 'elo', 'glicko2', 'bradley_terry'
MODEL_BLEND = 'blend'  # the three rating models of an identity pooled in log-odds (`blend.py`)
BLENDED: tuple[str, ...] = (MODEL_ELO, MODEL_GLICKO2, MODEL_BRADLEY_TERRY)
BLEND_DIGITS = 4  # decimals of the blend's weights, rounded once fitted
MODEL_NAMES = {  # as shown on visuals
    MODEL_UNIFORM: 'Uniform',
    MODEL_ELO: 'Elo',
    MODEL_GLICKO2: 'Glicko-2',
    MODEL_BRADLEY_TERRY: 'Bradley-Terry',
    MODEL_BLEND: 'Blend (Elo, Glicko-2, Bradley-Terry)',
}
PREDICTIONS_FOLDER = 'predictions'  # under `_data/`: one dated folder per evaluation
EVALUATION_JSON = 'evaluation.json'
CALIBRATION_CSV = 'calibration.csv'

# === Forecasts ===

FORECAST_JSON = 'forecast_params.json'  # beside the evaluation report: the forecasts' tuning (picks and scores)
FORECAST_BEST_OF = 5  # series length the command line quotes by default (Kick-Off upper round 1, the leagues)

# === Frozen forecasts ===

FROZEN_JSON = 'frozen.json'  # in `_data/predictions/<event folder>/` (the event's script in `_scripts/` names it)
TBD_TEAM = 'TBD'  # opponent name of a slot not filled yet
PLAYER_KEY = re.compile(r'p\d+')  # `opponentplayers` keys holding a player page (`p1dn` names, `c1` coaches)

# === Tuning ===

# Small hyperparameter grids, every combination run on the tuning season; the best one starts the bounded search
# keep, region_rate and qualifier_weight stay neutral on the grid (#75: as tuned before them), then move in the search
ELO_GRID: dict[str, tuple[float, ...]] = {
    'k': (16, 24, 32, 48),
    'shrink': (0, 0.25, 0.5),
    'offset': (0, -50, -100),
    'keep': (0,),
    'region_rate': (0,),
    'qualifier_weight': (1,),
}
GLICKO2_GRID: dict[str, tuple[float, ...]] = {
    'tau': (0.3, 0.6, 0.9),
    'start_rd': (200, 350),
    'shrink': (0, 0.25, 0.5),
    'keep': (0,),
    'region_rate': (0,),
    'qualifier_weight': (1,),
}
BT_GRID: dict[str, tuple[float, ...]] = {
    'half_life': (90, 180, 365),
    'l2': (0.1, 1, 10),
    'region_rate': (0,),
    'qualifier_weight': (1,),
}
# Lowest and highest value of each hyperparameter in the search (its grid's values included)
# offset stops at -400 (10:1 per game against an average side): on players, the search goes as low as it is let
# qualifier_weight stops at 1: a qualifier counts at most like a main event (a pick on 1 says the history doesn't
# want them reduced); above it, Glicko-2's ratings run away like at a high tau
# region_rate in each model's rating units: Elo points, Glicko-2's internal scale (173.7 points), Bradley-Terry's
# log-odds strengths
ELO_BOUNDS: dict[str, tuple[float, float]] = {
    'k': (4, 128),
    'shrink': (0, 1),
    'offset': (-400, 100),
    'keep': (0, 1),
    'region_rate': (0, 50),
    'qualifier_weight': (0.1, 1),
}
# tau stops at 2: far above Glickman's 0.3-1.2, and near 5 ratings run away (expected scores of exactly 0 or 1)
GLICKO2_BOUNDS: dict[str, tuple[float, float]] = {
    'tau': (0.1, 2),
    'start_rd': (50, 500),
    'shrink': (0, 1),
    'keep': (0, 1),
    'region_rate': (0, 0.3),
    'qualifier_weight': (0.1, 1),
}
BT_BOUNDS: dict[str, tuple[float, float]] = {
    'half_life': (30, 1500),
    'l2': (0.01, 100),
    'region_rate': (0, 0.3),
    'qualifier_weight': (0.1, 1),
}
LOG_SCALE = frozenset(
    {'k', 'tau', 'half_life', 'l2', 'qualifier_weight'}
)  # searched on a log scale: their ratios matter, not differences
TUNING_STEP = 0.1  # first moves of the search, as a share of each hyperparameter's (scaled) range
TUNING_MAX_EVALUATIONS = 60  # cap on the search's evaluations after the grid
TUNING_TOLERANCE = 0.01  # the search stops when its points are this close (share of the range), and
TUNING_LOSS_TOLERANCE = 1e-5  # their tuning log losses this close
TUNING_DIGITS = 4  # significant digits of a hyperparameter tried: nearer points are the same run
