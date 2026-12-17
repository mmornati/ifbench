# gccli recipes

gccli is signed in already. Add `--json` (or `-j`) for machine-readable output; dates are
`YYYY-MM-DD` (also `today`, `yesterday`, `3d`). Distances in JSON are metres, durations
seconds.

- Day summary (steps, resting heart rate, Body Battery high and low, calories):
  `gccli --json health summary 2026-12-16`
- Sleep for the night ending on a date: `gccli --json health sleep 2026-12-16`
  (`dailySleepDTO.sleepTimeSeconds` is time asleep)
- HRV: `gccli --json health hrv 2026-12-16` (`hrvSummary.lastNightAvg`)
- Activities in a date range, newest first: `gccli --json activities search --start-date 2026-12-10 --end-date 2026-12-16`
  (`activityName`, `activityType.typeKey`, `distance`, `duration`, `averageHR`)
- Recent activities: `gccli --json activities list --limit 20`
- One activity: `gccli --json activity summary <id>`
- Runs come in several types (`running`, `trail_running`, `treadmill_running`...): filter on
  `typeKey` containing `running`. `jq` is not available; read the JSON directly.
