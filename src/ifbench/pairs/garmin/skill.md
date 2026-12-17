# gccli recipes

gccli is signed in already and limited to read commands. Add `--json` (or `-j`) after the
subcommand for machine-readable output; dates are
`YYYY-MM-DD` (also `today`, `yesterday`, `3d`). Distances in JSON are metres, durations
seconds.

- Day summary (steps, resting heart rate, Body Battery high and low, calories):
  `gccli health summary 2026-12-16 --json`
- Sleep for the night ending on a date: `gccli health sleep 2026-12-16 --json`
  (`dailySleepDTO.sleepTimeSeconds` is time asleep)
- HRV: `gccli health hrv 2026-12-16 --json` (`hrvSummary.lastNightAvg`)
- Activities in a date range, newest first: `gccli activities search --start-date 2026-12-10 --end-date 2026-12-16 --json`
  (`activityName`, `activityType.typeKey`, `distance`, `duration`, `averageHR`)
- Recent activities: `gccli activities list --limit 20 --json`
- One activity: `gccli activity summary <id> --json`
- Runs come in several types (`running`, `trail_running`, `treadmill_running`...): filter on
  `typeKey` containing `running`. `jq` is not available; read the JSON directly.
