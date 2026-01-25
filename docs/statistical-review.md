# Statistical review of calibration data

A measurement point is often read several times and the reported
as-found/as-left value derived from the set. Replicates keep every
reading in that set; the outlier review tests the set for one wild
reading before the job can complete.

## Recording replicates

```sh
truemark --db lab.db measurement replicate-add 1 --actor alice \
  --phase as_found --value 10.02 --on 2026-12-05
truemark --db lab.db measurement replicate-list 1 --phase as_found
truemark --db lab.db measurement replicate-summary 1 --phase as_found
```

Replicates obey the same entry rules as point readings, as-left
replicates need an as-found reading first, and they freeze when
the job completes. The summary reports count, mean, sample
standard deviation, range and relative standard deviation; an
empty set answers count 0 with null statistics.

## Running the review

```sh
truemark --db lab.db measurement outlier-review 1 --actor alice \
  --phase as_found --on 2026-12-06
truemark --db lab.db measurement outlier-review-job --job 1 \
  --actor alice --phase as_found --on 2026-12-06
truemark --db lab.db measurement outlier-list --status flagged
```

Two tests run together, each where its table applies:

- **Grubbs** (two-sided 5%) for tabulated sample sizes 3–20, 25
  and 30: the largest deviation from the mean over the sample
  standard deviation.
- **Dixon Q** (two-sided 95%) for 3–10 replicates: the gap to the
  nearest neighbour over the range (r10), dropping the opposite
  extreme from the range at 8–10 (r11).

One review row per method stores the suspect value, statistic and
critical value as they stood. Fewer than three replicates, all
identical replicates, and sample sizes no table covers are
refused, never extrapolated. The job-wide sweep counts points it
skipped — too few replicates, identical replicates, or an
already-open review — by reason.

## Flag, hold, decide

A flagged review blocks job completion until it is decided:

```sh
truemark --db lab.db measurement outlier-hold 1 --actor bob \
  --on 2026-12-07 --note "checking fixture seating"
truemark --db lab.db measurement outlier-release 1 --actor bob \
  --on 2026-12-07 --note "re-measured; scatter is honest"
truemark --db lab.db measurement outlier-confirm 2 --actor alice \
  --on 2026-12-07 --note "dropped digit; excluded from reported value"
```

- **Hold** parks the review while the reading is investigated;
  held and flagged both block completion.
- **Release** accepts the reading as honest scatter. It needs a
  note and a second person: whoever ran the review cannot release
  their own flag.
- **Confirm** accepts the suspect as an outlier to exclude from
  the reported value, with the reason recorded.

Decisions are terminal. Re-running the review afterwards creates
fresh rows against the current replicates, so the history of what
was flagged, held and decided is never rewritten.
