# Proficiency testing

Proficiency testing (PT) and interlaboratory comparison rounds
check the laboratory against an assigned value from a provider.

## Rounds and results

`pt create` opens a round with the measurand, unit, assigned
value, its uncertainty and sigma_pt, the standard deviation for
proficiency assessment. `pt open` and `pt close` move the round
through its lifecycle. `pt record` stores a participant result
with its reported uncertainty; mark the laboratory's own result
with `--own-lab`. `pt list` and `pt show` inspect rounds.

## Scoring

`pt scored` computes, with exact decimal arithmetic:

- the z-score `(value - assigned) / sigma_pt`, judged by the
  ISO 13528 bands: satisfactory up to 2, questionable below 3,
  unsatisfactory from 3;
- the En number against the assigned uncertainty, satisfactory
  when its magnitude is at most 1;
- robust outlier flags from the median and median absolute
  deviation of the round, so one wild result does not distort
  the picture for everyone else.

`pt summary` aggregates verdict counts for a round.
`pt history` follows one participant across rounds and
`pt own-history` shows the laboratory's own track record.

## Trending, bias and performance

`pt trend` follows the laboratory's own z-score and En number for
one parameter round over round, with the change from the previous
round and a three-round rolling mean z. `pt bias` flags a
parameter as biased when at least three rounds all sit on the same
side of the assigned value with mean |z| of at least one, and as
drifting when the least-squares z slope reaches half a z per
round. `pt provider-performance` summarises the own-lab record per
provider and parameter, and `pt parameter-performance` ranks
parameters by satisfactory rate, worst first; both report verdict
counts, mean z, mean |En| and the worst |z| seen.

## Round management

Participants enrol with `pt enroll` at a fixed circulation
position (the next free slot by default) and an optional
submission deadline; `pt participants` lists them in circulation
order. The sample travels in that order: `pt dispatch` sends it
to a participant only once every earlier holder has returned it
or withdrawn, `pt receive` records receipt, `pt return` records
its return, and `pt withdraw` frees a position without
renumbering the laboratories behind it. `pt deadline` sets or
extends a submission deadline — never backwards — and a result
reported after its deadline stays flagged late until
`pt accept-late` accepts it with a named actor and a reason.
`pt submissions` shows each participant's window state
(on time, late, late-accepted, overdue, due soon, awaiting),
`pt management` combines circulation, window state and score in
one report, `pt management-summary` totals the round, and
`pt overdue` lists overdue and unaccepted-late participants
across all open rounds.

## Corrective action

A questionable or unsatisfactory result needs follow-up:
`pt corrective` records the corrective action text, and
`pt raise-nc` raises a nonconformance on a real job and links
it to the result in one transaction. Satisfactory results
cannot raise nonconformances.
