# Tournament brackets

How a bracket is rebuilt from Liquipedia and played many times. How to run it:
[`edh/brackets/README.md`](/edh/brackets/README.md).

## Contents

- [Double elimination](#double-elimination)
- [Where losers drop](#where-losers-drop)
- [Placements](#placements)
- [Simulation](#simulation)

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
