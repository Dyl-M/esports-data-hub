"""Rating models: per-game win probabilities from past games.

A side of a match is a tuple of members (a team name, a lineup, or the players of a roster). Its rating is the mean of
its members' ratings, and an update moves every member. Each model is told when a member first appears (with the
member it inherits from, if any) and when a member starts a new season, then predicts and learns one series at a time.
"""

# Standard library
import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

# Third-party
import numpy as np

# Local
from .constants import (
    BT_ITERATIONS,
    ELO_MEAN,
    ELO_SCALE,
    GLICKO2_SCALE,
    GLICKO2_TOLERANCE,
    GLICKO2_VOLATILITY,
    SECONDS_PER_DAY,
)

Members = tuple[str, ...]
Regions = tuple[str | None, str | None]  # each side's RLCS region (`pools.py`), None when unknown
NO_REGIONS: Regions = (None, None)


@dataclass(frozen=True)
class Context:
    """What a series' update needs beyond its sides and games.

    Attributes:
        when: Start time of the series.
        regions: Each side's region, for the region offsets.
        qualifier: Whether the series is part of a qualifier (Liquipedia tier type), weighted by `qualifier_weight`.
    """

    when: dt.datetime
    regions: Regions = NO_REGIONS
    qualifier: bool = False


# === Protocol ===


class RatingModel(Protocol):
    """What the walk-forward evaluation needs from a rating model."""

    def introduce(self, member: str, predecessor: str | None) -> None:
        """Start rating a member, from its predecessor's rating when it has one."""

    def new_season(self, member: str, continuity: float) -> None:
        """Pull a member's rating toward the mean at its first match of a new season.

        `continuity` is the share of the member's roster that was with it at its last match (0 when unknown).
        """

    def prepare(self, when: dt.datetime) -> None:
        """Get ready to predict matches starting at `when` (batch models refit here)."""

    def game_probability(self, first: Members, second: Members, regions: Regions = NO_REGIONS) -> float:
        """Return the probability that the first side wins a game."""

    def update(self, first: Members, second: Members, games: tuple[int, int], context: Context) -> None:
        """Learn from a series: games won by each side."""


class _Steps:
    """The protocol's steps doing nothing, for each model to override the ones it needs."""

    def introduce(self, member: str, predecessor: str | None) -> None:
        """Nothing to set up."""

    def new_season(self, member: str, continuity: float) -> None:
        """Nothing to pull toward the mean."""

    def prepare(self, when: dt.datetime) -> None:
        """Nothing to fit."""

    def update(self, first: Members, second: Members, games: tuple[int, int], context: Context) -> None:
        """Nothing to learn."""


@dataclass
class _EventWeights:
    """How much a series counts by its event: a qualifier's games count `qualifier_weight` times.

    Qualifiers whose field leaves out the region's best teams (the Kick-Off Opens, the Last Chance Qualifiers) rate
    teams against opponents rated mostly among themselves; the weight lets the tuning say how much they should move
    the ratings.

    Attributes:
        qualifier_weight: Weight of a qualifier's games (1 weighs them like any other).
    """

    qualifier_weight: float = 1.0

    def weight(self, context: Context) -> float:
        """Weight of a series' games."""
        return self.qualifier_weight if context.qualifier else 1.0


@dataclass
class _RegionOffsets:
    """One offset per RLCS region, in the model's rating units, learned from the series between two regions.

    Ratings only compare teams within the regions they play in; a region's offset says how its teams fare against
    the others'. Each cross-region series moves both regions' offsets by `region_rate` times the surprise (games won
    minus expected); a series within a region, or with a region unknown, leaves them be and gets no edge.

    Attributes:
        region_rate: Offset points per game of surprise (0 turns the offsets off).
    """

    region_rate: float = 0.0
    offsets: dict[str, float] = field(default_factory=dict, repr=False)

    def edge(self, regions: Regions) -> float:
        """The first side's advantage from the regions: its region's offset minus the other's."""
        crossing = _crossing(regions)
        if crossing is None:
            return 0.0
        first, second = crossing
        return self.offsets.get(first, 0.0) - self.offsets.get(second, 0.0)

    def learn(self, regions: Regions, surprise: float) -> None:
        """Move both regions' offsets after a cross-region series, by the first side's games won minus expected."""
        crossing = _crossing(regions)
        if crossing is None:
            return
        first, second = crossing
        self.offsets[first] = self.offsets.get(first, 0.0) + self.region_rate * surprise
        self.offsets[second] = self.offsets.get(second, 0.0) - self.region_rate * surprise


def _crossing(regions: Regions) -> tuple[str, str] | None:
    """Both regions of a cross-region series; None when one is unknown or both are the same."""
    known = [region for region in regions if region is not None]
    if len(known) == len(regions) and known[0] != known[1]:
        return known[0], known[1]
    return None


def _pull(shrink: float, keep: float, continuity: float) -> float:
    """Share of the gap to the mean removed at a new season: `shrink`, reduced by `keep` for a kept roster."""
    return shrink * (1 - keep * continuity)


# === Uniform ===


class Uniform(_Steps):
    """The baseline: every game is a coin flip, so every score of a series is as likely as under fair games."""

    @staticmethod
    def game_probability(first: Members, second: Members, regions: Regions = NO_REGIONS) -> float:
        """Return 1/2, whoever plays."""
        return 0.5


# === Elo ===


@dataclass
class Elo(_EventWeights, _RegionOffsets, _Steps):
    """Elo ratings updated per game: each side moves by `k` times its games won minus its games expected.

    The defaults are only for direct use: the evaluation always passes the values tuned on its grid.

    Attributes:
        k: Rating points per game of surprise.
        shrink: Share of the gap to the mean removed at a new season.
        offset: Starting rating of a member without predecessor, relative to the mean.
        keep: Share of the season's pull spared to a member whose roster stayed together (0 spares nothing).
    """

    k: float = 24.0
    shrink: float = 0.0
    offset: float = 0.0
    keep: float = 0.0
    ratings: dict[str, float] = field(default_factory=dict, repr=False)

    def introduce(self, member: str, predecessor: str | None) -> None:
        """Start from the predecessor's rating, else from the mean plus `offset`."""
        if predecessor is not None and predecessor in self.ratings:
            self.ratings[member] = self.ratings[predecessor]
        else:
            self.ratings[member] = ELO_MEAN + self.offset

    def new_season(self, member: str, continuity: float) -> None:
        """Pull the rating toward the mean by `shrink`, less for a kept roster (`keep`)."""
        pull = _pull(self.shrink, self.keep, continuity)
        self.ratings[member] = ELO_MEAN + (1 - pull) * (self.ratings[member] - ELO_MEAN)

    def game_probability(self, first: Members, second: Members, regions: Regions = NO_REGIONS) -> float:
        """Logistic in the rating gap (regions' offsets included): a gap of `ELO_SCALE` gives 10:1 odds."""
        gap = self._side(second) - self._side(first) - self.edge(regions)
        return 1 / (1 + 10 ** (gap / ELO_SCALE))

    def update(self, first: Members, second: Members, games: tuple[int, int], context: Context) -> None:
        """Move both sides by `k` times the first side's games won minus expected (weighted), and regions' offsets."""
        won, lost = games
        surprise = won - (won + lost) * self.game_probability(first, second, context.regions)
        step = self.k * self.weight(context) * surprise
        for member in first:
            self.ratings[member] += step
        for member in second:
            self.ratings[member] -= step
        self.learn(context.regions, surprise)

    def _side(self, members: Members) -> float:
        """Mean rating of a side's members."""
        return sum(self.ratings[member] for member in members) / len(members)


# === Glicko-2 ===


@dataclass(frozen=True)
class GlickoState:
    """A member's Glicko-2 state, on the internal scale (rating 1500 = 0).

    Attributes:
        mu: Rating.
        phi: Rating deviation.
        sigma: Volatility.
    """

    mu: float
    phi: float
    sigma: float


def glicko2_step(
    state: GlickoState,
    results: Sequence[tuple[float, float, float]],
    tau: float,
    expected_mu: float | None = None,
    weight: float = 1.0,
) -> GlickoState:
    """Run one Glicko-2 rating period (Glickman, *Example of the Glicko-2 system*).

    Args:
        state: The rated member before the period.
        results: Per game: opponent's rating, opponent's deviation, score (1 win, 0 loss).
        tau: System constant bounding the volatility change.
        expected_mu: Rating giving the expected scores (a team member's side mean); the member's own when None.
        weight: How many games each result counts for.

    Returns:
        The member after the period.
    """
    mu = state.mu if expected_mu is None else expected_mu
    terms = [_term(mu, *result) for result in results]
    variance = 1 / sum(weight * g**2 * e * (1 - e) for g, e, _ in terms)
    surprise = sum(weight * g * (s - e) for g, e, s in terms)
    sigma = _volatility(state, variance, variance * surprise, tau)
    phi = 1 / math.sqrt(1 / (state.phi**2 + sigma**2) + 1 / variance)
    return GlickoState(state.mu + phi**2 * surprise, phi, sigma)


def _term(mu: float, opponent: float, phi: float, score: float) -> tuple[float, float, float]:
    """A game's weight, expected score and actual score against an opponent of rating `opponent`, deviation `phi`."""
    weight = _g(phi)
    return weight, _expected(mu, opponent, weight), score


def _g(phi: float) -> float:
    """Weight of a game against an opponent of deviation `phi`."""
    return 1 / math.sqrt(1 + 3 * phi**2 / math.pi**2)


def _expected(mu: float, opponent: float, weight: float) -> float:
    """Expected score against an opponent."""
    return 1 / (1 + math.exp(-weight * (mu - opponent)))


def _volatility(state: GlickoState, variance: float, delta: float, tau: float) -> float:
    """New volatility, solved by the Illinois algorithm as in Glickman's step 5."""
    phi2, target = state.phi**2, math.log(state.sigma**2)

    def f(x: float) -> float:
        """Glickman's function of x = ln(sigma^2), decreasing, whose root gives the new volatility."""
        ex = math.exp(x)
        return ex * (delta**2 - phi2 - variance - ex) / (2 * (phi2 + variance + ex) ** 2) - (x - target) / tau**2

    low = target
    if delta**2 > phi2 + variance:
        high = math.log(delta**2 - phi2 - variance)
    else:
        steps = 1
        while f(target - steps * tau) < 0:
            steps += 1
        high = target - steps * tau
    f_low, f_high = f(low), f(high)
    while abs(high - low) > GLICKO2_TOLERANCE:
        middle = low + (low - high) * f_low / (f_high - f_low)
        f_middle = f(middle)
        if f_middle * f_high <= 0:
            low, f_low = high, f_high
        else:
            f_low /= 2
        high, f_high = middle, f_middle
    return math.exp(low / 2)


@dataclass
class Glicko2(_EventWeights, _RegionOffsets, _Steps):
    """Glicko-2 ratings, one rating period per series (each game an outcome against the other side).

    A side is the mean rating of its members, with the root mean square of their deviations. Each member is updated
    against the other side, its expected scores taken from its own side's mean rating. The regions' offsets (internal
    scale) shift the first side's rating in every expected score. The defaults are only for direct use: the evaluation
    always passes the values tuned on its grid.

    Attributes:
        tau: System constant bounding the volatility change.
        start_rd: Deviation of a member without predecessor, in rating points.
        shrink: Share of the gap to the mean removed at a new season.
        keep: Share of the season's pull spared to a member whose roster stayed together (0 spares nothing).
    """

    tau: float = 0.6
    start_rd: float = 350.0
    shrink: float = 0.0
    keep: float = 0.0
    states: dict[str, GlickoState] = field(default_factory=dict, repr=False)

    def introduce(self, member: str, predecessor: str | None) -> None:
        """Start from the predecessor's state, else at the mean with deviation `start_rd`."""
        if predecessor is not None and predecessor in self.states:
            self.states[member] = self.states[predecessor]
        else:
            self.states[member] = GlickoState(0.0, self.start_rd / GLICKO2_SCALE, GLICKO2_VOLATILITY)

    def new_season(self, member: str, continuity: float) -> None:
        """Pull the rating toward the mean by `shrink`, less for a kept roster (`keep`)."""
        state = self.states[member]
        pull = _pull(self.shrink, self.keep, continuity)
        self.states[member] = GlickoState((1 - pull) * state.mu, state.phi, state.sigma)

    def game_probability(self, first: Members, second: Members, regions: Regions = NO_REGIONS) -> float:
        """Expected score of the first side, both deviations combined, its rating shifted by the regions' offsets."""
        mu_1, phi_1 = self._side(first)
        mu_2, phi_2 = self._side(second)
        return _expected(mu_1 + self.edge(regions), mu_2, _g(math.hypot(phi_1, phi_2)))

    def update(self, first: Members, second: Members, games: tuple[int, int], context: Context) -> None:
        """Run one rating period for every member of both sides (both sides read before either changes)."""
        won, lost = games
        surprise = won - (won + lost) * self.game_probability(first, second, context.regions)
        (mu_1, phi_1), second_side = self._side(first), self._side(second)
        first_side = (mu_1 + self.edge(context.regions), phi_1)  # the edge counts in both sides' expected scores
        weight = self.weight(context)
        updates = self._period(first, (first_side, second_side), (won, lost), weight)
        updates |= self._period(second, (second_side, first_side), (lost, won), weight)
        self.states.update(updates)
        self.learn(context.regions, surprise)

    def _period(
        self,
        members: Members,
        sides: tuple[tuple[float, float], tuple[float, float]],
        games: tuple[int, int],
        weight: float,
    ) -> dict[str, GlickoState]:
        """New states of a side's members after a series: (side, other) ratings, `games` won and lost, their weight."""
        (mu, _), other = sides
        wins, losses = games
        results = [(*other, 1.0)] * wins + [(*other, 0.0)] * losses
        return {member: glicko2_step(self.states[member], results, self.tau, mu, weight) for member in members}

    def _side(self, members: Members) -> tuple[float, float]:
        """Mean rating and root mean square deviation of a side's members."""
        states = [self.states[member] for member in members]
        mu = sum(state.mu for state in states) / len(states)
        return mu, math.sqrt(sum(state.phi**2 for state in states) / len(states))


# === Bradley-Terry ===


@dataclass
class _GameLog:
    """Past series as arrays, extended at each refit with the series added since the last one.

    `entries` has one row per (series, member): series row, member index, signed weight (1 / side size for the first
    side, minus that for the second); `games` one row per series: games won by the first side, games played, time, the
    first side's edge from the regions' offsets.
    """

    _pending_entries: list[tuple[int, int, float]] = field(default_factory=list)
    _pending_games: list[tuple[int, int, float, float, float]] = field(default_factory=list)
    _arrays: tuple[np.ndarray, np.ndarray] | None = None
    _count: int = 0

    def __len__(self) -> int:
        """Number of series logged."""
        return self._count

    def add(
        self, members: Sequence[tuple[int, float]], games: tuple[int, int], time: float, extra: tuple[float, float]
    ) -> None:
        """Log a series: (member, signed weight) pairs, games won by each side, start time (s), (edge, weight)."""
        self._pending_entries.extend((self._count, member, sign) for member, sign in members)
        self._pending_games.append((games[0], games[0] + games[1], time, *extra))
        self._count += 1

    def arrays(self) -> tuple[np.ndarray, np.ndarray]:
        """All logged series: the entries and games arrays."""
        new = (_rows(self._pending_entries, 3), _rows(self._pending_games, 5))
        arrays = new if self._arrays is None else (_stack(self._arrays[0], new[0]), _stack(self._arrays[1], new[1]))
        self._arrays = arrays
        self._pending_entries, self._pending_games = [], []
        return arrays


def _rows(rows: Sequence[tuple[float, ...]], width: int) -> np.ndarray:
    """Rows of `width` values as an array, `width` columns wide even when there is none."""
    return np.array(rows, dtype=float).reshape(-1, width)


def _stack(old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """Rows of `new` appended to those of `old`."""
    return np.concatenate([old, new])


@dataclass
class BradleyTerry(_EventWeights, _RegionOffsets, _Steps):
    """Bradley-Terry strengths refitted on all past games before each match day.

    Maximizes the time-weighted likelihood of past games (a side's strength is the mean of its members', a game won
    with probability `sigmoid(first - second)`), with an L2 penalty pulling each member toward its prior: its
    predecessor's strength when it first appeared, else 0. Seasons need no shrinkage (`new_season` does nothing): old
    games fade with `half_life`. The regions' offsets (on the strength scale) add the first side's edge to each gap,
    the edge of a past series kept as it was when it was played.

    Attributes:
        half_life: Days after which a game counts half.
        l2: Strength of the pull toward the priors.
    """

    half_life: float = 180.0
    l2: float = 1.0
    _index: dict[str, int] = field(default_factory=dict, repr=False)
    _strengths: list[float] = field(default_factory=list, repr=False)
    _priors: list[float] = field(default_factory=list, repr=False)
    _log: _GameLog = field(default_factory=_GameLog, repr=False)
    _fitted_day: dt.date | None = field(default=None, repr=False)

    def introduce(self, member: str, predecessor: str | None) -> None:
        """Add a member, its prior (and starting strength) taken from its predecessor when known."""
        prior = 0.0
        if predecessor is not None and predecessor in self._index:
            prior = self._strengths[self._index[predecessor]]
        self._index[member] = len(self._strengths)
        self._strengths.append(prior)
        self._priors.append(prior)

    def prepare(self, when: dt.datetime) -> None:
        """Refit the strengths on the games before `when`, once per day."""
        if self._fitted_day != when.date() and len(self._log):
            self._strengths = self._fit(when.timestamp()).tolist()
        self._fitted_day = when.date()

    def game_probability(self, first: Members, second: Members, regions: Regions = NO_REGIONS) -> float:
        """Sigmoid of the strength gap, the regions' offsets included."""
        gap = self._side(first) - self._side(second) + self.edge(regions)
        return 1 / (1 + math.exp(-gap))

    def update(self, first: Members, second: Members, games: tuple[int, int], context: Context) -> None:
        """Store the series and move the regions' offsets; strengths change at the next refit."""
        won, lost = games
        surprise = won - (won + lost) * self.game_probability(first, second, context.regions)
        members = [(self._index[member], 1 / len(first)) for member in first]
        members += [(self._index[member], -1 / len(second)) for member in second]
        self._log.add(members, games, context.when.timestamp(), (self.edge(context.regions), self.weight(context)))
        self.learn(context.regions, surprise)

    def _side(self, members: Members) -> float:
        """Mean strength of a side's members."""
        return sum(self._strengths[self._index[member]] for member in members) / len(members)

    def _fit(self, now: float) -> np.ndarray:
        """Majorize-minimize steps on the penalized log likelihood, from the current strengths."""
        entries, games = self._log.arrays()
        rows, members, signs = entries[:, 0].astype(np.int64), entries[:, 1].astype(np.int64), entries[:, 2]
        won, played, times, edges, series_weights = games[:, 0], games[:, 1], games[:, 2], games[:, 3], games[:, 4]
        strengths, priors = np.array(self._strengths), np.array(self._priors)
        size = len(strengths)
        weight = series_weights * 0.5 ** ((now - times) / SECONDS_PER_DAY / self.half_life)
        # A gap is a weighted sum of strengths whose absolute weights add up to 2, so its square is at most
        # 2 * sum(|a_i| s_i^2): with a game's curvature at most n / 4, n |a_i| / 2 per member bounds the Hessian's
        # diagonal, and each step below is an ascent (majorize-minimize)
        bound = np.bincount(members, np.abs(signs) * (weight * played / 2)[rows], size) + self.l2
        for _ in range(BT_ITERATIONS):
            gap = np.bincount(rows, signs * strengths[members], len(games)) + edges
            residual = weight * (won - played / (1 + np.exp(-gap)))
            gradient = np.bincount(members, signs * residual[rows], size) - self.l2 * (strengths - priors)
            strengths += gradient / bound
        return strengths
