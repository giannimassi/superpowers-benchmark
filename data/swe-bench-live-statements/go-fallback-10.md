# Select only final failures for a Gauge rerun

Run Gauge with `--max-retry-count=2`. Some specs can fail on the first attempt and pass on a retry, while others fail every attempt. A subsequent run with `--failed` currently runs both groups.

Use the final result to select specs for the rerun. Specs that passed on a retry should be excluded.
