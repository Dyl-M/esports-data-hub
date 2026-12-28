# Rating predictions: how it works

This page explains the models behind `edh.predictions` and why they are built this way: **lineup identity** (who a
rating belongs to), then the **rating models**, how they are evaluated and how they **forecast** matches not played
yet. To run it (history scope, cache, command
lines, reading the lineups from Python, the evaluation report), see the
[rating predictions README](/edh/predictions/README.md).

## Contents

- [Lineup identity](#lineup-identity)
- [Rules](#rules)
- [Why causal](#why-causal)
- [Seasons](#seasons)
- [Lineup limits](#lineup-limits)
- [Rating models](#rating-models)
- [Walk-forward evaluation](#walk-forward-evaluation)
    - [Calibration](#calibration)
- [Forecasts](#forecasts)
- [Model limits](#model-limits)

## Lineup identity

A rating has to follow what actually plays: three players. Team names are a poor proxy for that:

- **Renames and organization swaps** keep the players under a new name (Chimichanga → LeaveNoWitness, G2 Esports → NRG):
  a rating keyed by name would start such a team from scratch.
- **Roster changes** keep the name with other players: a name whose whole roster left keeps a rating that no longer
  describes anyone.
- **Concurrent squads** share players at the same time: national teams (FURIA's players as Brazil at the FIFAe World
  Cup) or
  college teams. A table mapping old names to new ones would merge them, and mix two teams' results into one rating.

So ratings follow **lineups**: a team name together with the rosters it plays with while keeping a **core** of 2 players
out of 3. On the history (21.3k finished 3v3 matches since September 2023), the rules below find 5,460 lineups. 1,205
of them took their core from a lineup under another name, most often from January to May, when each split's open
qualifiers run. In 86 of these cases the earlier lineup kept playing (70 clubs, 12 national teams, 4 college teams):
the concurrent squads a table of renames would have merged.

## Rules

The history is read in date order, and each side of a match is placed in a lineup with what was known before that
match:

1. **Same name, core kept**: a side whose roster has at least 2 players of its name's latest roster carries that lineup
   on, whatever the time since its last match (an off-season included). The roster is updated, so changes chain
   along: $\lbrace a, b, c\rbrace \to \lbrace a, b, d\rbrace \to \lbrace a, d, e\rbrace$ stays one lineup. A substitute
   listed as a fourth player counts like the others.
2. **Otherwise, a new lineup**. It records as its **predecessor** the lineup it shares a core with, among those that
   played within the last **120 days**. With several candidates: club lineups first, then the most players in common,
   then the one that played last. When ratings come, a new lineup starts from its predecessor's rating instead of the
   default one.
3. **Kinds**: a side is **national** when its team icon is a flag, **college** in a collegiate event, a **club**
   otherwise. A club never takes a national or college lineup as its predecessor: such a squad is a side project of its
   players, its results say little about a club they form later. A national or college lineup may start from a club.
4. **No roster**: when fewer than 2 players are recorded (about 4% of sides), a side joins its name's lineup if that
   one played within the last 120 days (and keeps it recent), else a new lineup without players. The next roster under
   that name takes it over, unless that roster brings back the core of the name's last lineup with players, which then
   carries on as in rule 1.

The predecessor itself goes on unchanged, which settles renames and concurrent squads with the same rule:

| Case                           | What happens                                                                       |
|--------------------------------|------------------------------------------------------------------------------------|
| Rename (G2 Esports → NRG)      | NRG starts from G2's lineup; G2 Esports never plays again                          |
| National team (FURIA → Brazil) | Brazil starts from FURIA's lineup; both go on, each with its own results           |
| Core splits                    | The players who leave with a core form a new lineup from it; the others start anew |
| Same name, new players         | A new lineup without predecessor (unless the newcomers bring a core of their own)  |

## Why causal

A rule that looks at the whole history could tell a rename from a concurrent squad: if the old name plays again, it was
not a rename. But a prediction made before a match cannot see that future, and an evaluation run on identities it could
not have known would look better than the real thing. Placing each side with only the past keeps the walk-forward
evaluation honest: every identity is one a prediction could have used on that day.

The predecessor link is what makes this possible without guessing. At its first match, a new name sharing a core is
ambiguous; starting it from the core's lineup is the right prior in both cases (the same players), and keeping the two
lineups apart afterwards is right in both cases too (a renamed team's old name simply stops).

## Seasons

A season starts the day after the previous World Championship final, so off-season events, where the new rosters form,
count in the coming season (the dates: `SEASON_STARTS` in [`constants.py`](/edh/predictions/constants.py)). Seasons
don't break lineups: they mark where a rating carried over should be pulled back toward the mean, since a team's level
drifts more over an off-season than between two weeks of the same split.

## Lineup limits

- **The 2-of-3 core** treats a team that changes two players as new, even when the remaining player is its star.
  Player-level ratings (planned) address roster changes more finely.
- **120 days** is a measured window, not a fitted one: of the names that first appear with 2 players from another name,
  two thirds do so within 120 days of those players' last match together.
- **Kinds come from Liquipedia's presentation**: a club playing under a country name with a flag icon would count as
  national, and a college team playing outside collegiate events as a club in those events.
- **Missing rosters** are matched by name only, so a renamed team whose roster LPDB lacks is not linked to its
  predecessor until a roster is recorded.

## Rating models

A rating model gives, before a match, the probability $p$ that the first team wins **a game**. That is what the
league play simulator needs: with games taken as independent, a team needing $w$ more wins takes the series while the
other wins $j$ more games (fewer than it needs) with probability

$$
\binom{w-1+j}{j} p^{w} (1-p)^{j},
$$

its last win ending the series. In a best of 5 at 0-0, $p = 0.6$ gives the series with probability $0.683$. The
models learn from games too: a 3-0 says more than a 3-2, and every series score says how many games each team won,
even when the goals of each game are not recorded.

### Members and identities

A side of a match is a set of **members**, and its rating is the mean of its members' ratings; an update moves every
member. Three identities are compared, with the same models:

| Identity | A side's members                                          | A new member starts from               |
|----------|-----------------------------------------------------------|----------------------------------------|
| Name     | its team name                                             | the default rating                     |
| Lineup   | its [lineup](#lineup-identity)                            | its predecessor's rating, else default |
| Players  | its players (its lineup's latest roster if none recorded) | the default rating                     |

A member's first match of a new season pulls its rating toward the mean, since a team's level drifts more over an
off-season than within a split. The pull is $s (1 - k c)$, with $s$ and $k$ tuned and $c$ the roster's **continuity**:
the share of the side's current roster that was with the member at its latest match (0 when either roster is unknown).
A team that kept its three players is pulled by $s (1 - k)$, one whose player came back with two new teammates (or
with a stand-in) by nearly $s$: a rating earned by another roster says less about this one. A new lineup whose
predecessor last played in an earlier season is pulled too, as its predecessor would have been (its continuity taken
from the predecessor's latest roster): renaming over the off-season doesn't spare a team the shrinkage.

### Regions

Teams of an RLCS region mostly play each other, so a rating says how a team ranks within its region, and a region
whose level differs from another's leaves its teams over- or underrated when they meet: in the history, European sides
won more cross-region series than their ratings predicted in every season, while the smaller regions' sides won fewer.
Each region $r$ therefore carries an **offset** $o_r$ on the model's rating scale, added to the first side's rating
when the two sides come from different known regions (the **edge** $o_{r_1} - o_{r_2}$; 0 otherwise). After such a
series, with $g_1 - (g_1 + g_2) p$ the first side's games won minus expected (the surprise),

$$
o_{r_1} \leftarrow o_{r_1} + \eta \cdot \text{surprise}, \quad o_{r_2} \leftarrow o_{r_2} - \eta \cdot \text{surprise},
$$

with the rate $\eta$ tuned: region strength moves over time, so the offsets follow the latest cross-region results
instead of a fixed table. A side's region is the one most of its players (a strict majority) last played an RLCS
regional event in (an Open, a regional qualifier: the region is a segment of the event's page); a side without a
majority, or whose players never played one, has no region and no edge.

### Qualifiers

A qualifier (Liquipedia's tier type `Qualifier`) often lacks the best teams of its region: those already qualified or
invited, as in the Worlds Last Chance Qualifiers and the Club Championship's Opens. Its winners gain rating against
opponents rated mostly among themselves. Each game of a qualifier therefore counts $q$ times (tuned; 1 weighs it like
any other): Elo's step is $q K$ times the surprise, Glicko-2's rating period counts each game $q$ times (its sums of
expected-score variances and surprises are multiplied by $q$), and Bradley–Terry multiplies the series' time weight by
$q$.

### The four models

- **Uniform** (the baseline): $p = 1/2$ for every game, the probability model of the league play scenarios today.
- **Elo**: ratings $R$, $p = 1 / (1 + 10^{(R_2 - R_1)/400})$. After a series with $g_1$ games won and $g_2$ lost, each
  member of the first side gains $K (g_1 - (g_1 + g_2) p)$ and each member of the second side loses as much: games won
  minus games expected. Tuned: $K$, $s$, $k$, $\eta$, $q$, and the starting rating of a new member relative to the mean.
- **Glicko-2** (Glickman): each member carries a rating $\mu$, a deviation $\phi$ (how unsure the rating is) and a
  volatility $\sigma$. A series is one rating period, each game an outcome against the other side (its mean $\mu$ and
  root mean square $\phi$); a member's expected scores come from its own side's mean, so all members of a side get the
  same surprise, the less certain moving more. $p$ combines both deviations:
  $p = 1 / (1 + e^{-g(\phi) (\mu_1 - \mu_2)})$ with $\phi^2 = \phi_1^2 + \phi_2^2$ and
  $g(\phi) = 1 / \sqrt{1 + 3 \phi^2 / \pi^2}$, the edge added to $\mu_1$ (in both sides' expected scores). Tuned: $\tau$
  (how fast volatility moves), the starting deviation, $s$, $k$, $\eta$, $q$.
- **Bradley–Terry**: strengths $\theta$ fitted before each match day on **all** past games,
  $p = \sigma(\theta_1 - \theta_2)$ with $\sigma$ the logistic function. The fit maximizes

  $$
  \sum_{\text{series}} w \left( g_1 \log p + g_2 \log (1 - p) \right) - \frac{\lambda}{2} \sum_{m} (\theta_m - \pi_m)^2,
  $$

  where $w = 2^{-\text{age} / h}$ fades old games with a half-life $h$ and the prior $\pi_m$ is the predecessor's
  strength when the member appeared (0 otherwise). It is refitted by majorize-minimize steps from the previous day's
  strengths: a side's gap is a weighted sum of strengths whose absolute weights add up to 2, which bounds the
  curvature per member, so every step increases the objective. The edge is added to each gap, a past series keeping
  the edge it was played with. Tuned: $h$, $\lambda$, $\eta$ and $q$; no season shrinkage, the half-life already lets old
  results fade.

### The blend

The three models err differently: Elo reacts fast to recent form (and keeps the points won against opponents later
found weak), Bradley–Terry refits every strength on all past games (steadier against a streak, slower to credit a real
improvement), Glicko-2 tracks how sure each rating is. The **blend** of an identity pools its three models' per-game
probabilities in log-odds:

$$
p = \sigma\left( \sum_{m} w_m \mathrm{logit}(p_m) \right), \quad w_m \geq 0, \quad \sum_m w_m = 1,
$$

with $\mathrm{logit}(p) = \ln(p / (1 - p))$, $\sigma$ its inverse, each $p_m$ clipped like the log losses. The weights
are convex (a weighted mean of log-odds, no recalibration) and there is no intercept, since the ratings ignore which
team is listed first. A weight of 0 drops a model; equal log-odds give back the same $p$.

The blend is built from the models' predictions only: no replay of its own, no change to the models. Each model is
tuned first; the weights are then fitted on the **tuning season** with each model's picked hyperparameters, by the
same criterion, the series log loss (SLSQP under the simplex constraint, from the best single model, so the blend is
never worse than it on that season), rounded to 4 decimals, and the evaluation season is scored once with them, like
every model.

## Walk-forward evaluation

Matches are taken in date order. Each one is predicted with the ratings built from the matches **before** it, then
used to update them, so every prediction is one that could have been made that day (Bradley–Terry is refitted once per
day, on the previous days' games only). Walkovers are neither predicted nor learned from.

The history holds Liquipedia tiers 1 to 3 (S, A and B-Tier). B-Tier events (national cups, smaller regional circuits)
play many more teams and players against each other: learning from them lowered the log loss of every model and
identity on the tier 1 and 2 series too, so they are both learned from and scored.

- **Warm-up**: **RLCS 2024** (the history starts in September 2023) only builds the ratings, so that the tuning season
  starts with rated teams and crosses a season boundary, which the season shrinkage needs to be tuned at all.
- **Tuning**: each run is a pass over the whole history with one set of hyperparameters, scored by its series log loss
  on **RLCS 2025**; the lowest is kept. Every combination of a small grid is run first, then a bounded Nelder–Mead
  search starts from the best of them:
    - each hyperparameter is mapped to $[0, 1]$ over its bounds. $K$, $\tau$, $h$, $\lambda$ and $q$ matter by ratio, so
      they use a log scale, $x = \ln(v / v_{\min}) / \ln(v_{\max} / v_{\min})$; the others a linear one,
      $x = (v - v_{\min}) / (v_{\max} - v_{\min})$;
    - the first simplex steps $0.1$ along each axis (inward near the upper bound); the search stops when its points
      are within $0.01$ of each other and their log losses within $10^{-5}$, or after 60 evaluations;
    - values are rounded to 4 significant digits before a run, and a point already run is not run again.

  The grid's best is one of the runs, so the search can only improve on it. Runs are deterministic, so the pick does
  not depend on how many worker processes tune the models. A pick on a bound is reported: the optimum may lie beyond.
- **Evaluation**: **RLCS 2026** is scored once, with the hyperparameters picked on 2025. The ratings keep learning
  through 2026 (each match still predicted before it is learned from).
- **Blends**: once every model is tuned, each identity's blend is fitted on RLCS 2025 and scored on RLCS 2026 the same
  way ([the blend](#the-blend)).

For each series, with $y = 1$ when the first team won and $\hat{p}$ its predicted series probability:

| Score         | Definition                                                         | Uniform               |
|---------------|--------------------------------------------------------------------|-----------------------|
| Log loss      | mean of $-(y \log \hat{p} + (1 - y) \log (1 - \hat{p}))$           | $\ln 2 \approx 0.693$ |
| Brier score   | mean of $(\hat{p} - y)^2$                                          | $0.25$                |
| Accuracy      | share of series whose winner was given more than $1/2$             | $0.5$                 |
| Game log loss | the log loss of every game, from $p$                               | $\ln 2$               |

Scores are also split by tier, by experience (both lineups with at least 10 matches before, or not), across regions
(both sides' regions known and different) and after a last-chance event (a side whose players' latest regional event
was a Worlds Last Chance Qualifier or a Club Championship Open, whose field leaves out the region's best teams), and
series
predictions are grouped into 10 bins of predicted probability to check calibration: in a calibrated model, the series
predicted around 70% are won about 70% of the time.

### Calibration

The saved bins follow the team LPDB lists first, but the ratings ignore that order: a series predicted at $p$ for the
first team is the same prediction as one at $1 - p$ for the second. Calibration is therefore read from the
**favorite's side**, the team given $q = \max(p, 1 - p)$, at least one half (`favorite_calibration`). A bin from $a$
to $b$ with $b \leq 0.5$ (the second team favored) is mirrored onto the bin from $1 - b$ to $1 - a$: its mean
prediction $m$ becomes $1 - m$ and its share won $w$ becomes $1 - w$. It is then merged with the bin it lands on, both
means weighted by series. Each series thus lands where its favorite's chance puts it, except a prediction exactly on
an edge: $p = 0.3$ gives $q = 0.7$, which joins the bin below 0.7, since a bin includes its lower edge and a mirrored
one its upper edge. The uniform model has no favorite and is left out. Above the diagonal, favorites win more often
than predicted (the model is too cautious); below, it is overconfident.

## Forecasts

A forecast predicts a match not played yet, at a time $t$ (the start of its day). It is built to be **the prediction
the walk-forward evaluation would make** for that match, so the evaluation's scores carry over:

- **Same replay**: every match starting before $t$ is replayed with the walk-forward's own steps (same order, members
  introduced and pulled toward the mean the same way, walkovers registered but not learned from); later matches are
  left out. Bradley–Terry is fitted at $t$.
- **Sides as they stand**: a team is its latest appearance in the history under its name: its lineup and that match's
  roster. A roster given explicitly (a signing, a team renamed since) replaces the latest one for the **players**
  identity only; the name and lineup identities keep following the name, since a roster alone cannot place a side in
  a lineup without the match that would start it.
- **The forecast's season**: members are registered as at a match of $t$'s season, so a team last seen in an earlier
  season is pulled toward the mean exactly as at its first match of the new season.
- **Cold starts**: a team the history never saw is rated by its name; a player never seen starts from the default
  rating. Both are reported per forecast: on players, Elo's starting offset sits at its bound (see
  [Model limits](#model-limits)), so a single new player weighs heavily on a roster's mean.
- **Hyperparameters**: picked like the evaluation's, but on the **season before the forecast's** (RLCS 2026 for the
  Kick-Off), and scored on the matches of the forecast's season played so far as a check (on the tuning season itself,
  in-sample, before the first of them). The forecasts use these picks, not the evaluation's (picked on RLCS 2025): the
  evaluation measures the method, the forecasts use its most recent fit. The blends' weights are fitted on the same
  season, from these picks.

A forecast keeps the per-game probability $p$: a series' probability follows from it and the series length
([series](#rating-models)), so the length of a round needs not be known when the forecast is made.

**Frozen forecasts.** In a bracket only the first round's pairings are known in advance, so an event is frozen as
**every pair of its teams**: $n(n-1)/2$ pairs, 276 for the Kick-Off's 24, each with $p$ for every model and identity,
before its first day and never rewritten. Once the event is played, the series that took place are looked up among
the pairs and scored like the evaluation (log loss of the series from $p$ and the length actually played, uniform as
the bar): a genuine out-of-sample test, since the file predates every result. Each team takes the roster the event
lists for it (the players identity); the name and lineup identities follow the team's name, so a team never seen
under that name is a cold start there. An event can be frozen more than once before it starts, under different
models or a different history: the RLCS 2027 Kick-Off was frozen before the region, roster continuity and qualifier
adjustments, then again with them, and with them but its regional Opens left out of the history. Almost all of its
2027 results being the Opens (the Coupe de France Slash 2026 is the only other link, one Open winner against three
partnered teams), the last two tell whether the Open winners' gains were real form or weak opposition. The scores
are split by **pool**: series between two partnered teams, between two Open winners, and across the two, where the
Open winners' **lift** is the series they won against the partnered teams next to the sum of their forecast chances
in those series: fewer wins than forecast means their ratings were inflated before the event. On the Kick-Off (46
series, 12 across), the Open winners won 5 of 12, against 8.3 forecast by Elo on players in the first freeze, 7.7 by
the blend on players with the adjustments and 6.5 with the Opens also left out; that last file scores best overall
(series log loss 0.584 with the blend on players, uniform 0.693).

**Only series are scored, never final places.** In a bracket, a team's place depends on every other result on its
path (who it meets, and when, follows from the other matches played at the same time), so the chances of a place are
correlated across teams and compound every series forecast with the bracket's structure. Their score would not say
which forecast was wrong, so places are not drawn either: the predicted bracket shows the paths.
A frozen file holds every model's $p$ for every pair, so a blend needs no freeze of its own: it is computed from the
file with the weights of the tuning whose picks the file used, those weights saved before the event starts so the
event stays out of sample.

## Model limits

- **Games are taken as independent** within a series, with the same $p$: momentum and adaptation are ignored.
- **Order of the opponents**: the first team listed by Liquipedia wins most series (it is often the better seed; the
  evaluation reports the share, `first_team_share`, about two thirds of RLCS 2026). The ratings don't use the order,
  but a constant "the first team wins that share" already beats uniform: the baseline to beat is uniform, as in the
  simulator, not the best constant.
- **Local search**: Nelder–Mead finds a local minimum near the grid's best; the grid only guards against a poor start.
  The pick fits RLCS 2025: more freedom in the search means more room to fit that season's noise, which only the
  evaluation season can show. Bounds are set from what a value means, never from the evaluation season's score, which
  would leak it into the tuning.
- **Picks on a bound**: on players, Elo's starting offset goes as low as the search lets it (a new player is weaker than
  the average rated player); it stops at −400, 10:1 per game against an average side. Glicko-2's $\tau$ stops at 2,
  far above Glickman's suggested 0.3–1.2: much higher, ratings run away until expected scores round to 0 or 1, where
  the rating period is undefined. Both are better answered by a cold-start prior (P5) than by wider bounds. The
  qualifier weight $q$ stops at 1, a qualifier counting at most like a main event: most picks land on or near it (only
  Elo on players reduces qualifiers clearly, $q \approx 0.75$), so the history doesn't want qualifier results counted
  much less. Above 1, Glicko-2's ratings run away as at a high $\tau$.
- **No LAN / online effect**, and every tier weighs the same (only qualifiers get their own weight). Region offsets are learned only from cross-region
  series, which are rare outside the international events: between two of them, an offset stays where the last one
  left it.
- **The blend's weights see the tuning season twice**: the models' hyperparameters were picked on it too, so their
  predictions there are slightly optimistic and the weights may lean toward the model that fits that season best. With
  two free weights the room to overfit is small, and the evaluation season sees neither. One set of weights holds for
  the whole season: a model better in some contexts (new rosters, cross-region series) is not weighted by context.
  Models that agree add nothing: on players, Glicko-2 gets a weight of 0 next to Elo and Bradley–Terry.
