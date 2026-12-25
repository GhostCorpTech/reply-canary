# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [SemVer](https://semver.org/).

## [1.0.0] - 2026-12-25

### Added

- `compare`, `baseline` and `check` commands and the same functions as a library.
- Paired probes for the system prompt, instructions, accuracy and long context, described in YAML.
- A sequential test that may stop after any batch with a 1% false alarm bound for exchangeable pairs.
- Hard spending cap, reserves before sending and separate accounting of unknown costs.
- `reply-canary-proxy`: an HTTP proxy that swaps the model, touches the system prompt or drops context in a known share of requests.
- Evaluation on calibration, development and frozen holdout panels plus live checks, with every number rebuilt by `eval.report --check`.
- Demo with access keys, daily limits, streamed progress, English and Russian, light and dark themes.
