# Evidence by source

The [recomputed pilot and simulation](MEASUREMENTS.md) answer different questions. Run `python -m eval.report --check` from the repository root in the locked development environment. The command revalidates the probe order, scores, applicable tasks, spending bounds, synthetic panel generation, tables and any registered confirmatory pool. It works offline and fails on a mismatched report.

### What the live pilot established

A third-party OpenAI-compatible endpoint supplied the reported model aliases and usage. Its transformations are outside our view. During the pilot we extended the request timeout after the first lost dispatch. Starting with zero-based slot 12 in the request ledger, profile G requested disabled thinking. Long responses still reached the generation cap. Technical failures prevented completion of a balanced pilot. We closed collection when the availability guard fired. No failed slot was sent twice. The developmental data includes repeated controls, interventions and slots where the request was ineligible for a transformation. Compare like profiles in the receipts before interpreting exploratory differences. These are individual calls, not independent full detection trials.

The published responses contain local scores and equality digests for studio-authored probes. We exclude API credentials, endpoint addresses, free text, headers and diagnostics. The receipts support recomputation of the tables from the markers, tasks and usage. They cannot reconstruct a model response or audit a text parser. Fixtures test the parser separately.

### Protocol for a future measurement

* Freeze a working completion profile after development. The proposed primary scenario removes the system role on 30% of B calls, behavioral signs only. N80 is the earliest total dispatch count where at least 80% of all attempted checks have a change verdict. Count unresolved and failed trials in the operational denominator. A blank N80 means the target was missed at the cap.
* Collect whole panels of paired slots from the same time window. A, unchanged B, profile swap, system addition, replacement, removal and context truncation use separate paid calls. Context truncation only removes the early fact on eligible probes. Frequency refers to the probability of selecting a B slot. Holdout seeds and collection windows must be distinct from development. Do not select only usable paths.
* A/A, then every single intervention at 10%, 30% and 100%. Keep assignment independent of the prompts. Sample B from the chosen arm at that slot. Every competitor sees the same complete path, its own stopping rule and only its completed prefix. A saved historical reference and a concurrent control are distinct experiments.
* Compare the equal-weight process to a gap in joint success calibrated on development A/A with sign flips, and a single-look paired permutation max statistic. Use predeclared single-signal ablations and a profile without token counts. The deployed test uses one preselected profile.
* Report detections by cumulative calls, no detection, inconclusive outcomes, service failures, first contributing signal and price coverage. Resample independent panels as whole clusters to obtain approximate simultaneous bands across the five looks and invert the band for N80. Reusing the same panel does not add endpoint evidence. Independent live replications need separate binomial intervals for misses and false alarms.
* With zero alarms in n independent fixed-size controls the exact one-sided 95% upper limit is `1 − 0.05^(1/n)`. A small development pool cannot certify a one-percent false-alarm rate. At zero observed alarms, at least 299 independent checks would be needed. Repeated historical checks and cache-coupled queries violate the independence assumption.

### Reproduce

Run `python -m eval.simulation` to regenerate the synthetic file, `python -m eval.pilot_report` for the live pilot summary from the committed rows and `python -m eval.tables` for the tables. Run `python -m eval.report --check` to verify everything. Only the operator's separately authorized collector with `--live` can generate external calls. Synthetic collection is the default.

For a holdout, archive the preregistered plan and data hashes. The release checker loads `eval/evidence/confirmatory/protocol.json`, validates each panel and compares the replay to `metrics.json`. Additional independent A/A and end-to-end trials, demo duration, live prices and bootstrap stability must be reviewed before publishing endpoint sensitivity.
