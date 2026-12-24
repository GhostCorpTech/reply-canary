"""Numerical sections shared by documentation. No network, current date or keys."""

import json
from pathlib import Path
from statistics import median

from reply_canary.billing import Tariff, Usage
from reply_canary.probes import unique_object

from .pilot_report import PUBLIC, statistics


def read(name):
    return json.loads((PUBLIC / name).read_bytes(), object_pairs_hook=unique_object)


def render():
    raw = read("pilot.json")
    live = statistics(raw)
    synth = read("simulation.json")
    outcomes = []
    profiles = live["profiles"]
    for k, data in profiles.items():
        errors = data["errors"]
        outcomes.append(
            f"| {k} | {data['attempts']} | {data['valid']} | {errors.get('truncated', 0)} | {sum(errors.values()) - errors.get('truncated', 0)} | {data['latency_ms_min_median_max'][1]:g} |"
        )
    table = [
        "<!-- Computed by python -m eval.tables -->",
        "",
        "# Development run",
        "",
        "Third-party OpenAI-compatible endpoint. The endpoint reports these model aliases and may modify the messages. The route and the underlying model cannot be identified from these observations.",
        "",
        *(f"- {k} = `{p['model']}`" for k, p in profiles.items()),
        "",
        "| Profile | Attempts | Scored | Truncated | Other failures | Median ms on scored replies |",
        "|---|---:|---:|---:|---:|---:|",
        *outcomes,
        "",
        f"Scored **{live['valid']} of {live['attempted']}** attempts. Measurements serve development only.",
        "",
        "| Intervention | Complete pairs / attempts | Marker lost | Marker gained | Input delta, min / median / max |",
        "|---|---:|---:|---:|---|",
    ]
    for variant, info in live["exploratory_pairs"].items():
        delta = info["input_delta_min_median_max"]
        table.append(
            f"| {variant} | {info['valid']} / {info['paired']} | {info['marker_lost']} | {info['marker_gained']} | "
            + (" / ".join(map(str, delta)) if delta else "unavailable")
            + " |"
        )
    table += [
        "",
        "The no-op arm uses fresh responses. The swap includes generation settings. Each changed task reuses its control across variants. Small paired counts and mixed development settings limit interpretation.",
        "",
        "## Spending in USD under the recorded tariff assumptions",
        "",
        f"- The configured cap was ${raw['cap'] / 10**9:.6f}.",
        f"- For {live['unpriced_calls']} attempts the exact price is unknown.",
        f"- Usage-based charges with complete pricing total ${live['known_nano_usd'] / 10**9:.9f}.",
        f"- The upper estimate for all calls reporting usage is ${live['with_usage_upper_nano_usd'] / 10**9:.9f}.",
        f"- The held reserve for unmetered attempts is ${live['unmetered_reserve_nano_usd'] / 10**9:.9f}.",
        f"- Together the priced amounts, full-input estimates and lost-call reserves reach ${live['held_or_known_nano_usd'] / 10**9:.9f}.",
        "",
        "These figures use the submitted ceilings, usage counters and rounded-up tariff snapshot. The final invoice may differ.",
        "",
        "## Coverage and technical risk",
        "",
    ]
    for arm, profile in profiles.items():
        for family, control in sorted(profile["control_probes"].items()):
            table.append(
                f"- {arm} / {family} · {control['marker']} of {control['n']} valid controls honored the marker."
            )
        sub = [r for r in raw["rows"] if r["profile"] == arm]
        costs = [
            Tariff(**raw["profiles"][arm]["tariff"]).upper(Usage.model_validate(r["usage"]))
            for r in sub
            if r["usage"]
        ]
        if costs:
            table.append(
                f"- {arm} · {profile['missing_cache']} cached-token counters missing. Median no-discount estimate per metered call ${median(costs) / 10**9:.9f}."
            )
    table += [
        "",
        "## Separate synthetic comparison",
        "",
        f"Each independently generated scenario uses {synth['trials']:,} paths. An extra synthetic control calibrated the joint-gap rule. Empty N80 means the detection fraction stayed below 80% by 120 total calls. The stress case violates the conditional null by design.",
        "",
        "| Setting | Policy | Alarms by end | N80 calls | Mean calls |",
        "|---|---|---:|---:|---:|",
    ]
    for scenario, cases in sorted(synth["results"].items()):
        for method, d in sorted(cases.items()):
            table.append(
                f"| {scenario} | {method} | {d['detections'][-1]} | {d['n80'] if d['n80'] else '—'} | {d['mean_calls']:.2f} |"
            )
    table += [
        "",
        "The synthetic rates describe the specified generator. Endpoint false alarms, partial replacement sensitivity and request counts await an independent test set.",
    ]
    return "\n".join(table) + "\n"


def publish(check=False):
    target = Path("docs/MEASUREMENTS.md")
    rendered = render()
    if check:
        if target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Measurements differ from evidence")
    else:
        target.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    publish()
