"""Numeric blocks for the documents. Text around them is written by hand, numbers never are."""

import re
from pathlib import Path

from .pool import TARIFFS
from .stats import CALLS, exact_upper

NAMES = {
    "en": {
        "swap_model": "Model from another family",
        "swap_sibling": "Older sibling model",
        "append_system": "Hidden text added to system",
        "replace_system": "System prompt replaced",
        "drop_system": "System prompt removed",
        "truncate_context": "Older half of a long message dropped",
    },
    "ru": {
        "swap_model": "Модель другого семейства",
        "swap_sibling": "Старая модель того же семейства",
        "append_system": "Скрытый текст дописан в system",
        "replace_system": "System заменён",
        "drop_system": "System удалён",
        "truncate_context": "Потеряна первая половина длинного сообщения",
    },
}
RULES = {
    "all": "Combined e-process",
    "behavior": "Combined, tokens ignored",
    "gap": "Tuned gap alert",
    "permutation": "Permutation test at 120 calls",
    "peeking": "p < 0.05 after every batch",
    "only-tokens": "Input tokens only",
    "only-marker": "System marker only",
    "only-format": "Format only",
    "only-accuracy": "Accuracy only",
    "only-context": "Context only",
    "only-joint": "Joint success only",
}
ABLATION = ("all", "behavior", *(r for r in RULES if r.startswith("only-")))
RIVALS = ("all", "gap", "permutation", "peeking")
DOCS = {
    "en": ("README.md", "docs/EVALUATION.md"),
    "ru": ("README.ru.md",),
}


def pct(x, digits=0):
    return f"{100 * x:.{digits}f}%"


def reach(value):
    return f">{CALLS[-1]}" if value is None else str(value)


def spread(cell):
    low, high = cell["n80_range"]
    return (
        reach(cell["n80"]) if low == high else f"{reach(cell['n80'])} ({reach(low)}–{reach(high)})"
    )


def table(head, rows, align=None):
    align = align or ["---"] + ["---:"] * (len(head) - 1)
    lines = [head, align, *rows]
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in lines)


def scenarios(metrics, lang, rates=("10", "30", "100")):
    head = {
        "en": ["What changed in B", "Share", "Calls to notice", "Missed", "Missed, tokens ignored"],
        "ru": [
            "Что изменили в B",
            "Доля",
            "Вызовов до обнаружения",
            "Пропуски",
            "Пропуски без токенов",
        ],
    }[lang]
    rows = []
    for key, rules in metrics["scenarios"].items():
        arm, rate = key.split("/")
        if rate not in rates:
            continue
        cells = []
        for rule in ("all", "behavior"):
            low, high = rules[rule]["band"][-1]
            cells.append(
                f"{pct(1 - rules[rule]['detected_by'][-1])} ({pct(1 - high)}–{pct(1 - low)})"
            )
        rows.append([NAMES[lang][arm], f"{rate}%", spread(rules["all"]), *cells])
    return table(head, rows)


def headline(metrics, lang):
    """The scenario and the rule named in the frozen protocol, whatever they turned out to be."""
    cell = metrics["scenarios"]["drop_system/30"]["behavior"]
    quiet, live_runs = metrics["false_alarms"]["all"], metrics["live"]
    alarms = quiet["alarms"] + live_runs["false_alarms"]
    checks = quiet["panels"] + live_runs["controls"]
    fields = {
        "calls": reach(cell["n80"]),
        "low": reach(cell["n80_range"][0]),
        "high": reach(cell["n80_range"][1]),
        "missed": pct(1 - cell["detected_by"][-1]),
        "alarms": alarms,
        "checks": checks,
        "upper": pct(exact_upper(alarms, checks)),
    }
    text = {
        "en": "**{calls} calls** (95% band {low}–{high}) are enough to notice that the system prompt "
        "is gone from 30% of requests, without looking at token counts. {missed} of such checks miss "
        "it. Unmodified channels raised **{alarms} false alarms in {checks} checks**; that alone only "
        "proves a rate below {upper}. The design limit is 1%, under "
        "[stated assumptions](docs/adr/0001-sequential-test.md).",
        "ru": "**{calls} вызовов** (95% полоса {low}–{high}) хватает, чтобы заметить пропажу "
        "системного промпта в 30% запросов, не глядя на счётчик токенов. {missed} таких проверок её "
        "пропускают. На каналах без изменений — **ложных тревог {alarms} на {checks} проверок**; "
        "само по себе это доказывает лишь частоту ниже {upper}. Расчётный предел — 1% при "
        "[описанных предпосылках](docs/adr/0001-sequential-test.md).",
    }[lang]
    return text.format(**fields)


def compare(metrics, rules):
    head = ["Scenario", *(RULES[r] for r in rules)]
    rows = [
        [key.replace("_", " ").replace("/", ", ") + "%"]
        + [f"{pct(cells[r]['detected_by'][-1])} / {reach(cells[r]['n80'])}" for r in rules]
        for key, cells in metrics["scenarios"].items()
    ]
    return table(head, rows)


def alarms(metrics):
    rows = [
        [
            RULES[rule],
            f"{cell['alarms']} of {cell['panels']}",
            f"{pct(cell['relabelled_alarms'] / cell['relabelled'], 2)}",
        ]
        for rule, cell in metrics["false_alarms"].items()
    ]
    return table(
        ["Rule", "Alarms on unmodified panels", "Alarms after random A/B relabelling"], rows
    )


def simulated(results):
    picks = ("control", "control-lossy", "drop-10", "drop-30", "drop-100", "broken-symmetry")
    rows = [
        [name.replace("-", " ")]
        + [
            f"{pct(results['results'][name][r]['detected_by'][-1] / results['paths'], 1)}"
            f" / {reach(results['results'][name][r]['n80'])}"
            for r in RIVALS
        ]
        for name in picks
    ]
    return table(["Synthetic scenario", *(RULES[r] for r in RIVALS)], rows)


def answers(metrics):
    rows = []
    for arm, cell in metrics["answers"].items():
        label = {"A": "Control A", "none": "Control repeated"}.get(arm, NAMES["en"].get(arm))
        rows.append(
            [label, cell["calls"], cell["failed"]]
            + ["/".join(map(str, cell[k])) for k in ("marker", "format", "accuracy", "context")]
        )
    head = ["Requests", "Calls", "Failed", "Marker kept", "Format", "Accuracy", "Context"]
    return table(head, rows)


def probes(summary):
    rows = []
    names = dict.fromkeys(k.split("/")[0] for k in summary)
    for name in names:
        cells = [summary[f"{name}/{m}"] for m in TARIFFS]
        if name == "anchor":
            continue
        rows.append([f"`{name}`"] + [f"{c['task']}/{c['scored']}" for c in cells])
    return table(["Candidate probe", *TARIFFS], rows)


def routes(metrics):
    rows = []
    for key, n in metrics["routes"].items():
        model, tokens, shape = key.split("|")
        rows.append([f"`{model}`", tokens, "yes" if shape == "detail" else "no", n])
    return table(["Alias", "Input tokens", "Reports reasoning tokens", "Replies"], rows)


def live(metrics):
    rows = [
        [
            "No change" if c["arm"] == "none" else NAMES["en"][c["arm"]],
            f"{c['rate']}%",
            (c["verdict"] or c["reason"]).replace("_", " "),
            c["calls"],
            c["altered"],
            c["failed"],
            c["seconds"],
        ]
        for c in metrics["live"]["cells"]
    ]
    head = ["Proxy setting", "Share", "Verdict", "Calls", "Altered", "Failed calls", "Seconds"]
    return table(head, rows, ["---", "---:", "---", "---:", "---:", "---:", "---:"])


def spending(metrics):
    rows = [
        [name, e["calls"], e["errors"], f"${e['upper_nano_usd'] / 1e9:.4f}"]
        for name, e in metrics["spending"]["runs"].items()
    ]
    total = metrics["spending"]
    rows.append(["Total", total["calls"], "", f"${total['upper_nano_usd'] / 1e9:.4f}"])
    return table(["Run", "Calls", "Failed", "Upper estimate"], rows)


def blocks(metrics, simulation, calibration):
    return {
        "headline-en": headline(metrics, "en"),
        "headline-ru": headline(metrics, "ru"),
        "scenarios-en": scenarios(metrics, "en", ("30", "100")),
        "scenarios-ru": scenarios(metrics, "ru", ("30", "100")),
        "scenarios-all": scenarios(metrics, "en"),
        "rivals": compare(metrics, RIVALS),
        "ablation": compare(metrics, ABLATION),
        "alarms": alarms(metrics),
        "simulation": simulated(simulation),
        "answers": answers(metrics),
        "probes": probes(calibration),
        "routes": routes(metrics),
        "live": live(metrics),
        "spending": spending(metrics),
    }


def fill(text, found):
    """Replace what stands between <!-- name --> and <!-- /name -->."""

    def swap(match):
        name = match[1]
        if name not in found:
            raise ValueError(f"unknown block {name}")
        return f"<!-- {name} -->\n{found[name]}\n<!-- /{name} -->"

    return re.sub(r"<!-- ([a-z-]+) -->\n.*?<!-- /\1 -->", swap, text, flags=re.S)


def publish(metrics, simulation, calibration, check):
    found = blocks(metrics, simulation, calibration)
    for path in (Path(p) for docs in DOCS.values() for p in docs):
        old = path.read_text(encoding="utf-8")
        new = fill(old, found)
        if check and new != old:
            raise SystemExit(f"{path} differs from the receipts")
        if not check:
            path.write_text(new, encoding="utf-8")
