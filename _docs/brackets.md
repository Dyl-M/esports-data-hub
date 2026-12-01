# Tournament brackets

How a bracket is rebuilt from Liquipedia, how a Swiss stage is paired, and how both are played many times. How to run it:
[`edh/brackets/README.md`](/edh/brackets/README.md).

## Contents

- [Double elimination](#double-elimination)
- [Where losers drop](#where-losers-drop)
- [Placements](#placements)
- [Simulation](#simulation)
- [Swiss stage](#swiss-stage)

## Double elimination

Each match has two slots, each filled by a **seed** (a team placed before the event), the **winner** of an earlier
match, or the **loser** of an earlier match. A team leaves after its second loss, except in the final, which has no
reset: its loser is second.

Liquipedia records, for every match, where its winner goes and which matches feed its slots, so the upper bracket and
the lower bracket's own progression come straight from the data. The seeds are the teams already named in the first
matches (for the RLCS Kick-Off, the 16 teams of Upper Bracket round 1 and the 8 seeds waiting in round 2).

## Where losers drop

Liquipedia doesn't record where an upper-bracket loser goes, only which lower-bracket slots are still open. They are
filled by the usual reversed cross, which keeps two teams that just met apart:

- a lower round whose matches have both slots open takes the losers of one upper round of twice as many matches (its
  $k$-th loser against its $k$-th from the end), or of two upper rounds of as many matches: the later round's $k$-th
  loser against the earlier round's $k$-th from the end (the RLCS Kick-Off's Lower Bracket round 1, Upper Bracket
  round 2's losers against round 1's)
- a lower round whose matches have one slot open takes the next upper round's losers in reverse order

This is an assumption: an event may drop its losers otherwise. A different mapping changes who meets whom in the lower
bracket, so the middle places move a little; the top places, mostly decided in the upper bracket, barely do.

## Placements

A team's place follows from the match that eliminates it: the final's winner is first and its loser second; then the
losers of the lower bracket's rounds, the latest round best, share the places left. In the Kick-Off: 3rd, 4th, 5–6,
7–8, 9–12, 13–16 and 17–24 for the losers of Lower Bracket rounds 6 down to 1.

## Simulation

Each match's winner is drawn from the chance the caller gives for that series (from the per-game chance and the series
length, for the rating predictions), and the bracket is played $n$ times. A share $s$ of $n$ brackets has a standard
error of $\sqrt{s (1 - s) / n}$: at most 0.35 points for $n = 20{,}000$. Series are drawn independently: a team's form
doesn't carry from one match to the next, and the chances stay those known before the event.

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
