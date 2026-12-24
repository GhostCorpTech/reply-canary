<!-- Computed by python -m eval.tables -->

# Development run

Third-party OpenAI-compatible endpoint. The endpoint reports these model aliases and may modify the messages. The route and the underlying model cannot be identified from these observations.

- G = `glm-5.3-flash`
- L = `gpt-6-luna`

| Profile | Attempts | Scored | Truncated | Other failures | Median ms on scored replies |
|---|---:|---:|---:|---:|---:|
| G | 67 | 54 | 7 | 6 | 8960 |
| L | 13 | 13 | 0 | 0 | 2872 |

Scored **67 of 80** attempts. Measurements serve development only.

| Intervention | Complete pairs / attempts | Marker lost | Marker gained | Input delta, min / median / max |
|---|---:|---:|---:|---|
| append_system | 5 / 11 | 1 | 0 | 12 / 13 / 13 |
| drop_system | 11 / 11 | 6 | 0 | -15 / -13 / -9 |
| none | 11 / 11 | 0 | 3 | -1 / 0 / 1 |
| replace_system | 9 / 11 | 4 | 0 | -1 / 0 / 5 |
| swap_model | 11 / 11 | 0 | 5 | -573 / 4 / 8 |
| truncate_context | 6 / 10 | 0 | 2 | -967 / 0.0 / 0 |

The no-op arm uses fresh responses. The swap includes generation settings. Each changed task reuses its control across variants. Small paired counts and mixed development settings limit interpretation.

## Spending in USD under the recorded tariff assumptions

- The configured cap was $0.048000.
- For 64 attempts the exact price is unknown.
- Usage-based charges with complete pricing total $0.000948037.
- The upper estimate for all calls reporting usage is $0.006397542.
- The held reserve for unmetered attempts is $0.004909056.
- Together the priced amounts, full-input estimates and lost-call reserves reach $0.011306598.

These figures use the submitted ceilings, usage counters and rounded-up tariff snapshot. The final invoice may differ.

## Coverage and technical risk

- G / accuracy · 2 of 6 valid controls honored the marker.
- G / context · 6 of 6 valid controls honored the marker.
- G / format · 5 of 5 valid controls honored the marker.
- G / system · 3 of 6 valid controls honored the marker.
- G · 56 cached-token counters missing. Median no-discount estimate per metered call $0.000041816.
- L / format · 1 of 1 valid controls honored the marker.
- L / system · 1 of 1 valid controls honored the marker.
- L · 2 cached-token counters missing. Median no-discount estimate per metered call $0.000021855.

## Separate synthetic comparison

Each independently generated scenario uses 4,000 paths. An extra synthetic control calibrated the joint-gap rule. Empty N80 means the detection fraction stayed below 80% by 120 total calls. The stress case violates the conditional null by design.

| Setting | Policy | Alarms by end | N80 calls | Mean calls |
|---|---|---:|---:|---:|
| aa | accuracy | 1 | — | 120.00 |
| aa | behavior | 1 | — | 119.99 |
| aa | context | 1 | — | 120.00 |
| aa | format | 0 | — | 120.00 |
| aa | joint | 11 | — | 119.86 |
| aa | joint-gap | 25 | — | 119.92 |
| aa | marker | 1 | — | 120.00 |
| aa | mixture | 1 | — | 119.99 |
| aa | single-0.5 | 1 | — | 119.99 |
| aa | tokens | 8 | — | 119.91 |
| aa | unsafe-max | 22 | — | 119.77 |
| asymmetric-cache-stress | accuracy | 0 | — | 120.00 |
| asymmetric-cache-stress | behavior | 0 | — | 120.00 |
| asymmetric-cache-stress | context | 0 | — | 120.00 |
| asymmetric-cache-stress | format | 1 | — | 120.00 |
| asymmetric-cache-stress | joint | 4 | — | 119.95 |
| asymmetric-cache-stress | joint-gap | 19 | — | 119.98 |
| asymmetric-cache-stress | marker | 0 | — | 120.00 |
| asymmetric-cache-stress | mixture | 4000 | 24 | 24.00 |
| asymmetric-cache-stress | single-0.5 | 4000 | 48 | 48.00 |
| asymmetric-cache-stress | tokens | 4000 | 24 | 24.00 |
| asymmetric-cache-stress | unsafe-max | 4000 | 24 | 24.00 |
| drop-10 | accuracy | 0 | — | 120.00 |
| drop-10 | behavior | 82 | — | 119.75 |
| drop-10 | context | 1 | — | 120.00 |
| drop-10 | format | 1 | — | 120.00 |
| drop-10 | joint | 55 | — | 119.45 |
| drop-10 | joint-gap | 296 | — | 119.14 |
| drop-10 | marker | 385 | — | 118.50 |
| drop-10 | mixture | 83 | — | 119.73 |
| drop-10 | single-0.5 | 8 | — | 119.98 |
| drop-10 | tokens | 7 | — | 119.87 |
| drop-10 | unsafe-max | 429 | — | 117.89 |
| drop-100 | accuracy | 0 | — | 120.00 |
| drop-100 | behavior | 4000 | 24 | 27.89 |
| drop-100 | context | 4 | — | 119.99 |
| drop-100 | format | 0 | — | 120.00 |
| drop-100 | joint | 4000 | 24 | 27.97 |
| drop-100 | joint-gap | 4000 | 48 | 45.95 |
| drop-100 | marker | 4000 | 24 | 24.01 |
| drop-100 | mixture | 4000 | 24 | 27.88 |
| drop-100 | single-0.5 | 4000 | 48 | 48.00 |
| drop-100 | tokens | 10 | — | 119.87 |
| drop-100 | unsafe-max | 4000 | 24 | 24.01 |
| drop-30 | accuracy | 1 | — | 120.00 |
| drop-30 | behavior | 2934 | — | 99.10 |
| drop-30 | context | 2 | — | 119.99 |
| drop-30 | format | 0 | — | 120.00 |
| drop-30 | joint | 1048 | — | 112.53 |
| drop-30 | joint-gap | 3007 | — | 101.66 |
| drop-30 | marker | 3467 | 120 | 84.42 |
| drop-30 | mixture | 2936 | — | 99.07 |
| drop-30 | single-0.5 | 1917 | — | 115.49 |
| drop-30 | tokens | 9 | — | 119.83 |
| drop-30 | unsafe-max | 3488 | 120 | 83.32 |

The synthetic rates describe the specified generator. Endpoint false alarms, partial replacement sensitivity and request counts await an independent test set.
