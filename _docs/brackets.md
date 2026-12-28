# Tournament brackets

How a bracket is rebuilt from Liquipedia, how a Swiss stage is paired, how both are played many times, and which single
bracket the cards draw. How to run it: [`edh/brackets/README.md`](/edh/brackets/README.md).

## Contents

- [Double elimination](#double-elimination)
- [Where losers drop](#where-losers-drop)
- [Hybrid elimination](#hybrid-elimination)
- [League Open](#league-open)
- [Placements](#placements)
- [Simulation](#simulation)
- [Predicted bracket](#predicted-bracket)
- [Swiss stage](#swiss-stage)

## Double elimination

Each match has two slots, each filled by a **seed** (a team placed before the event), the **winner** of an earlier
match, or the **loser** of an earlier match. A team leaves after its second loss, except in the final, which has no
reset: its loser is second.

Liquipedia records, for every match, where its winner goes and which matches feed its slots, so the upper bracket and
the lower bracket's own progression come straight from the data. The seeds are the teams named in the upper bracket's
matches (for the RLCS Kick-Off, the 16 teams of Upper Bracket round 1 and the 8 seeds waiting in round 2); once played,
Liquipedia names the lower bracket's teams too, but those dropped there.

A bracket may stop before a single winner: an RLCS Opens' GSL group ends with four matches whose winners qualify, two
in the upper bracket (two wins) and two in the lower one (two wins, one loss). The losers of the last upper round then
still drop; only a lone final keeps its loser.

## Where losers drop

Liquipedia doesn't record where an upper-bracket loser goes, only which lower-bracket slots are still open. They are
filled as follows:

- a lower round whose matches have both slots open takes the losers of one upper round of twice as many matches, side
  by side (the 1st loser against the 2nd, the 3rd against the 4th: all six played Kick-Off Opens GSL groups), or of two
  upper rounds of as many matches in a reversed cross: the later round's $k$-th loser against the earlier round's
  $k$-th from the end (the RLCS Kick-Off's Lower Bracket round 1, Upper Bracket round 2's losers against round 1's)
- a lower round whose matches have one slot open takes the next upper round's losers in reverse order, which keeps two
  teams that just met apart (checked on the GSL groups too)

The Kick-Off's rules are an assumption: an event may drop its losers otherwise. A different mapping changes who meets
whom in the lower bracket, so the middle places move a little; the top places, mostly decided in the upper bracket,
barely do.

## Hybrid elimination

The RLCS Opens and the Club Finale end with an 8-team hybrid elimination (the "AFL Final Eight"), as the rulebook sets
it: an upper group (seed 1 against 4, 2 against 3) whose winners go to the semifinals and losers to the lower bracket
quarterfinals, a lower group (5 against 8, 6 against 7) whose winners go to the quarterfinals and losers out, then
single elimination. Liquipedia records the lower group's path but leaves the upper group unlinked, and its losers drop
straight, unlike the rules above. So this bracket is built from the rulebook, taking only the teams and the match ids
from Liquipedia: upper match $k$'s loser joins quarterfinal $k$, its winner the semifinal of the other quarterfinal,
which keeps the two teams of an upper match apart until the final. All four played Kick-Off Opens (EU, NA, SAM, MENA)
follow these links. Places: 1st and 2nd for the final, 3–4, 5–6 and 7–8 for the losers of the semifinals, the
quarterfinals and the lower group, kept shared (a Club League Open settles a tie on its last qualifying spot with a
tiebreaker match, not by seed).

## League Open

An RLCS 2027 Club League Open fills its region's remaining Club League places: a double elimination, two Swiss groups,
two GSL groups of 8, then a last stage, whose shape sets the spots. Only the GSL groups and the last stage are played
here, once the 16 teams are known (Liquipedia's pages, Dec 28, 2026):

| Regions        | Last stage                                                                                | Spots |
|----------------|-------------------------------------------------------------------------------------------|-------|
| EU             | the hybrid elimination's first two rounds: upper group winners and quarterfinal winners   | 4     |
| MENA, SAM      | the same, then a tiebreaker match between the quarterfinals' losers                       | 5     |
| NA, OCE        | GSL places 1–2 qualify straight; two matches between the groups' 3rd and 4th places       | 6     |
| APAC, SSA      | the same, then a tiebreaker match between those two matches' losers                       | 7     |

Every last-stage match whose winner goes nowhere hands out a spot, so each played Open hands out exactly the region's
spots, and a team's chances add up to them across the field. Each region's shape is read from the page's brackets
(their sizes), not from a table.

**Pairings**: LPDB doesn't link the GSL places to the last stage, nor the upper group to the quarterfinals, so they
come from the rules. With $A_k$ the $k$-th place of group A (places split by seed, as the rulebook breaks GSL ties):

- the hybrid's upper group plays $A_1$ against $B_2$ and $B_1$ against $A_2$ (seeds 1 against 4, 2 against 3), its
  lower group $A_3$ against $B_4$ and $B_3$ against $A_4$ (5 against 8, 6 against 7); this reproduces the first four
  matches of the three played Kick-Off Opens with recorded GSL groups (EU, NA, SAM). Upper match $k$'s loser joins
  quarterfinal $k$, as in the full [hybrid elimination](#hybrid-elimination)
- the NA-style matches pair the 3rd and 4th places as the hybrid's lower group does. The pages don't say how: an
  **assumption**, to check once they are seeded. The other choice, each group's 3rd against its own 4th, changes the
  chances of the teams placed 3rd and 4th, not of those qualifying straight

The two groups play symmetric roles (swapping them swaps the matches 1 and 2 of each pair), so which group is A
changes no team's chance. It matters once last-stage matches are played, since a played match must hold the teams its
pairing puts there: group A is the group of the first team Liquipedia names in the hybrid's first upper match (its
1st place: true of the three played Kick-Off Opens), else the first group by bracket id. GSL groups are best of 5,
the last stage best of 7: the series length is the caller's, as everywhere in the package.

## Placements

A team's place follows from where it leaves the bracket. First the winners of the matches whose winner goes nowhere:
the champion of a full bracket, or the qualifiers of one that stops early, the upper bracket's before the lower's. Then
the losers eliminated, the latest round best. Teams leaving at the same stage share a range of places. In the Kick-Off:
1st and 2nd for the final, then 3rd, 4th, 5–6, 7–8, 9–12, 13–16 and 17–24 for the losers of Lower Bracket rounds 6 down
to 1. In a GSL group: 1–2 and 3–4 for the upper and lower qualifiers, 5–6 and 7–8 for the losers of lower rounds 2
and 1.

A shared range can be split by seed, the better seed first, as the RLCS rulebook does for its GSL groups (ties on
bracket placement go to the initial seed, and places 1 to 4 seed the hybrid bracket). Liquipedia stores no seed, so a
bracket seeded in its first round gives them by its layout: seed 1 against the last, then each pair where a bracket by
seed puts it (for 8 teams: 1–8, 4–5, 2–7, 3–6). On the Kick-Off Opens' EU and NA groups, this matches the rulebook's
seeding from the Swiss places, and the EU groups' places 1 to 4 are the ones the hybrid bracket was seeded with.

## Simulation

Each match's winner is drawn from the chance the caller gives for that series (from the per-game chance and the series
length, for the rating predictions), and the bracket is played $n$ times. A share $s$ of $n$ brackets has a standard
error of $\sqrt{s (1 - s) / n}$: at most 0.35 points for $n = 20{,}000$. Series are drawn independently: a team's form
doesn't carry from one match to the next, and the chances stay those known before the event.

Matches already played keep their real winner in every sample (a chance of 1 or 0), so the shares are conditional on
the results so far; the remaining series are drawn as above. A played match whose winner is not one of the two teams
the bracket puts there is an error: the drop rules above went another way than the event's.

The simulated places are neither drawn nor scored: a team's place depends on every other result played at the same
time (who it meets, and when), so places are correlated across teams and say little on their own. The predicted bracket
below shows the paths; a played event is scored series by series
([frozen forecasts](/_docs/predictions.md#forecasts)).

## Predicted bracket

To draw a single bracket, the **predicted path** plays it once with every favorite winning: in each match, the team
with a series chance of at least $\frac{1}{2}$ against the opponent the path brings there advances (the first team
listed on an even chance), and the other goes where the bracket sends its loser. Each match then shows that pairing's
series chance, so both sides add up to 100% and every team appears once per round.

It is not the most likely final standing, nor a summary of the shares: the chance that every favorite wins is the
product of their chances, small over 46 series, and one upset changes every match after it. A team can be the favorite
of a match on the path and still lose it in most samples. The predicted bracket shows one outcome, the most natural
to read. Showing each slot's most likely team instead was tried and dropped: slots
taken separately mix alternative futures (a team both advancing and dropping from the same match), which reads as a
contradiction.

## Swiss stage

Sixteen teams play best-of series until each has 3 wins (it advances) or 3 losses (it is out): five rounds, always
33 series, since the pools of equal records keep the same sizes (8 series, 8, 8, then 6 and 3). The rules are the RLCS
Club Championship's (§2.2.2 and §2.2.7 of its rulebook) for the pools and the final places; the rulebook doesn't say
how teams are paired, so the pairing comes from the Kick-Off Opens' eight Swiss groups on Liquipedia (264 series), which
it reproduces exactly:

- **Round 1**: seed $k$ against seed $k + 8$
- **Later rounds**: the teams with the same record are sorted by Buchholz score (highest first), then seed; the first
  plays the last it hasn't met yet, and so on down the pool (the next-to-last when the last is a rematch). When every
  pairing of a pool has a rematch, the pool is paired first against last regardless
- **Buchholz score**: the sum of the opponents' match wins **minus losses**, at the time of the pairing. The rulebook's
  definition (§2.1) counts the wins only, but that one fails to reproduce round 5 of two groups (EU and NA group A),
  and Liquipedia's own Buchholz scores go negative: the stage is played on wins minus losses

**Final places**: record, then game difference, then Buchholz score (with the final records), then seed, as in the
rulebook and Liquipedia's standings. Game difference comes second, so a simulation needs each series' final score,
not only its winner: the caller gives the chance of every final score (from the per-game chance, for the rating
predictions), and the draw picks one. Places within a record matter later: they seed the next stage (the Opens' GSL
groups cross the two Swiss groups' places, the Finale's hybrid elimination takes places 1 to 8).

**Scope**: this is the RLCS 2027 Swiss format, not Swiss in general. Other events change the number of teams and the
win and loss thresholds, the round 1 pairing (1 against 16, random or region-aware draws), later pairings (random draws
within a pool, fixed priority tables), the Buchholz score, the series length (often longer only for the series that
decide advancement or elimination) and the final tiebreakers. None of these is configurable yet.
