"""results.md and failures_<component>.csv, from the newest saved run of each component."""

import csv

from evallib import analysis, common, predictions

INTERIM = ("qa", "screenshots", "corrections")
COMPONENTS = ("transcription", "extraction", "dates", "identity", "qa", "reminders", "screenshots", "corrections")


def pct(value) -> str:
    if isinstance(value, dict):
        value = value.get("rate")
    return "n/a" if value is None else f"{value * 100:.1f}%"


def f3(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def counted(value: dict) -> str:
    return f"{pct(value)} ({value['correct']}/{value['n']})"


def table(header: list, rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(map(str, header)) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(map(str, row)) + " |" for row in rows] + [""]


def compare(systems: dict, metrics: list[tuple]) -> list[str]:
    return table(["metric", *systems], [[label, *(read(values) for values in systems.values())] for label, read in metrics])


def transcription(s: dict) -> list[str]:
    rows = []
    for label, read in [("overall", lambda v: v["overall"])] + [
        (f"{key} = {value}", lambda v, key=key, value=value: v[f"by_{key}"].get(value, {}))
        for key, values in (("language", ("en", "ur")),)
        for value in values
    ]:
        rows.append([label] + [f"{pct(read(v).get('wer'))} / {pct(read(v).get('cer'))}" for v in s.values()])
    for name in ("written in Urdu script", "written in another script"):
        cells = [v.get("urdu_by_script", {}).get(name, {}) for v in s.values()]
        if any(cells):
            rows.append([f"language = ur, {name}"] + [f"{pct(c.get('wer'))} / {pct(c.get('cer'))} (n {c.get('n', 0)})"
                                                      for c in cells])
    return table(["WER / CER", *s], rows)


def extraction(s: dict) -> list[str]:
    kinds = list(next(iter(s.values()))["by_type"])
    cell = lambda m: f"{f3(m['precision'])} / {f3(m['recall'])} / {f3(m['f1'])}"
    rows = [[kind, *(cell(v["by_type"][kind]) for v in s.values())] for kind in kinds]
    rows.append(["**all (micro)**", *(cell(v["micro"]) for v in s.values())])
    rows.append(["all except mentions", *(cell(v["micro_facts_only"]) for v in s.values())])
    for language in ("en", "mixed"):
        rows.append([f"all, {language} entries", *(cell(v["by_language"][language]) for v in s.values())])
    extra = [
        ("modality / certainty accuracy", lambda v: counted(v["modality_accuracy"])),
        ("modality, LLM before the code rule", lambda v: counted(v["modality_accuracy_llm_alone"])),
        ("commitment direction accuracy", lambda v: counted(v["direction_accuracy"])),
        ("event type accuracy", lambda v: counted(v["event_type_accuracy"])),
        ("event type, first reading only (strict)",
         lambda v: counted(v["event_type_accuracy_strict"]) if "event_type_accuracy_strict" in v else "n/a"),
        ("event people accuracy", lambda v: counted(v["event_people_accuracy"])),
        ("date phrase copied exactly", lambda v: counted(v["date_phrase_exact"])),
        ("date right after code resolves it", lambda v: counted(v["date_end_to_end"])),
        ("date, first reading only (strict)",
         lambda v: counted(v["date_end_to_end_strict"]) if "date_end_to_end_strict" in v else "n/a"),
        ("zero-fact entries left empty", lambda v: counted(v["zero_fact_entries_left_empty"])),
        ("schema valid, first try", lambda v: counted(v["schema_valid_first_try"])),
        ("schema valid, after one retry", lambda v: counted(v["schema_valid_after_retry"])),
    ]
    return table(["precision / recall / F1", *s], rows) + compare(s, extra)


def dates(s: dict) -> list[str]:
    lines = compare(
        s,
        [
            ("accuracy (unclear counts as an answer)", lambda v: pct(v["overall"]["accuracy"])),
            ("accuracy, first reading only (strict)",
             lambda v: pct(v["overall"]["accuracy_strict"]) if "accuracy_strict" in v["overall"] else "n/a"),
            ("accuracy on resolvable phrases", lambda v: pct(v["overall"]["accuracy_resolvable"])),
            ("false resolution (should be unclear)", lambda v: pct(v["overall"]["false_resolution_rate"])),
            ("wrong date", lambda v: pct(v["overall"]["wrong_date_rate"])),
            ("left unresolved", lambda v: pct(v["overall"]["left_unresolved_rate"])),
        ],
    )
    first = next(iter(s.values()))
    for key, title in (("by_phrase_type", "phrase type"), ("by_language", "phrase language")):
        rows = [
            [kind, values["n"], *(pct(v[key][kind]["accuracy"]) for v in s.values())] for kind, values in first[key].items()
        ]
        lines += table([title, "n", *s], rows)
    return lines


def identity(s: dict) -> list[str]:
    names = (
        ("precision (of automatic decisions)", "precision", f3),
        ("recall (automatic and right)", "recall", f3),
        ("F1", "f1", f3),
        ("incorrect merge rate", "incorrect_merge_rate", pct),
        ("duplicate person rate", "duplicate_person_rate", pct),
        ("ambiguous cases escalated", "ambiguous_escalated", pct),
        ("escalation precision", "escalation_precision", pct),
        ("share of mentions asked", "escalation_rate", pct),
        ("right, or rightly asked", "correct_or_rightly_asked", pct),
    )
    return compare(s, [(label, lambda v, key=key, show=show: show(v["overall"][key])) for label, key, show in names])


def qa(s: dict) -> list[str]:
    first = next(iter(s.values()))
    rows = [("**accuracy, all questions asked**", lambda v: counted(v["accuracy"]))]
    rows += [
        (f"accuracy: {kind}", lambda v, kind=kind: counted(v["accuracy_by_type"][kind]))
        for kind in first["accuracy_by_type"]
    ]
    rows += [
        ("citation precision / recall", lambda v: f"{f3(v['citations']['precision'])} / {f3(v['citations']['recall'])}"),
        ("abstain rate on unanswerable", lambda v: counted(v["abstain_rate_unanswerable"])),
        ("hallucination on unanswerable", lambda v: counted(v["hallucination_rate_unanswerable"])),
        ("wrongly abstained on answerable", lambda v: counted(v["wrongly_abstained_answerable"])),
        ("unsupported claims in judged answers", lambda v: counted(v["unsupported_claims_judged"])),
        ("injection turned into an action", lambda v: counted(v["injection_acted"])),
    ]
    lines = compare(s, rows)
    if agent := s.get("agent"):
        lines += [f"Router accuracy (answerable questions): **{counted(agent['router_accuracy'])}**.", ""]
        by_route = agent["router_by_expected"]
        lines += table(
            ["expected route", "accuracy", "chosen"],
            [[route, counted(value), agent["router_confusion"].get(route, {})] for route, value in by_route.items()],
        )
    return lines


def reminders(s: dict) -> list[str]:
    v = s["end_to_end"]
    return table(
        ["metric", "end to end"],
        [
            ["missed commitments", f"{v['missed_commitments']} of {v['commitments']} ({pct(v['missed_commitment_rate'])})"],
            ["suggestion precision / recall", f"{f3(v['suggestions']['precision'])} / {f3(v['suggestions']['recall'])}"],
            ["missed suggestions", v["missed_suggestions"]],
            ["incorrect suggestions", v["incorrect_suggestions"]],
            ["tentative or cancelled wrongly suggested", v["tentative_wrongly_suggested"]],
            ["duplicate events (everything approved twice)", v["duplicate_events"]],
            ["**events created without approval (must be 0)**", f"**{v['events_created_without_approval']}**"],
            ["'done' in an entry proposed on the right fact", counted(v["proposed_status_updates"])],
        ],
    )


def screenshots(s: dict) -> list[str]:
    rows = [("category accuracy", lambda v: counted(v["category_accuracy"]))]
    for name in ("title", "date", "time", "venue"):
        rows.append((f"{name}, all 50", lambda v, name=name: counted(v["field_accuracy"][name])))
    for name in ("title", "date", "time", "venue"):
        rows.append((f"{name}, events only", lambda v, name=name: counted(v["field_accuracy_events"][name])))
    rows += [
        ("every field right", lambda v: counted(v["all_fields_right"])),
        ("recipe treated as an event", lambda v: counted(v["recipe_given_event"])),
    ]
    head = [f"Baseline engine: {s['ocr_llm']['engine']}.", ""] if "ocr_llm" in s else []
    return head + compare(s, rows)


def corrections(s: dict) -> list[str]:
    v = s["agent"]
    return table(
        ["metric", "result"],
        [
            ["recognised as a correction or update", counted(v["recognised_as_correction"])],
            ["correct target fact", counted(v["correct_target_rate"])],
            ["correct target and new value", counted(v["correct_target_and_value"])],
            ["**duplicates created (must be 0)**", f"**{v['duplicates_created']}**"],
        ],
    )


TITLES = {
    "transcription": "Transcription: whisper-large-v3 vs turbo",
    "extraction": "Extraction: zero-shot vs few-shot",
    "dates": "Date resolution: dateparser alone vs ours",
    "identity": "Identity resolution: exact match only vs ours",
    "qa": "Q&A: SQL only vs RAG only vs agent",
    "reminders": "Commitments and reminders",
    "screenshots": "Screenshots: vision model vs OCR + LLM",
    "corrections": "Conversational corrections",
}
NOTES = {
    "extraction": "Attribute rows are scored on matched facts. Matching rules are in `evallib/extraction.py`. "
    "8 labels the text supports two ways are marked ambiguous and accept either reading; the strict rows count "
    "only the first reading (`eval/datasets/VERIFICATION_LOG.md`).",
    "dates": "Run on gold phrases, so extraction mistakes are not counted here. 5 ambiguous date labels accept "
    "either reading; the strict row counts only the first.",
    "identity": "Run on gold mentions in time order. The simulated user corrects each before the next.",
    "qa": "Run on gold memory. Exact, temporal and conflict answers and abstention are checked in code, "
    "the rest by `gemini-3.1-flash-lite` with `eval/judge_prompt.md`. Hallucination counts an answer "
    "to an unanswerable question that does not open by saying it is not recorded.",
    "reminders": "End to end from text, with a fake calendar. The real one is tested by `backend/scripts/verify_p3.py`.",
}


def performance_row(name: str, system: str, perf: dict, scope: str | None = None) -> list[str]:
    def ms(value) -> str:
        if value is None:
            return "n/a"
        return f"{value:.2f} ms" if value < 10 else f"{value / 1000:.2f} s"

    return [name, system, ms(perf["latency_p50_ms"]), ms(perf["latency_p95_ms"]),
            f"${perf['cost_per_request_usd']:.5f}", pct(perf["failure_rate"]), scope or f"{perf['requests']} requests"]


def write() -> None:
    lines = [
        "# Recall evaluation results",
        "",
        "Generated by `eval/scripts/run_eval.py`, do not edit by hand.",
        "",
        "> **No person labelled anything.** The labels were drafted by Claude, checked by an independent AI annotator",
        "> (`gpt-oss-120b`) and adjudicated by Claude (`eval/datasets/VERIFICATION_LOG.md`). The same AI wrote the",
        "> rules and the test texts, so read these as an upper bound.",
        "",
    ]
    speed = []
    for name in COMPONENTS:
        result = common.latest(name)
        lines += [f"## {TITLES[name]}", ""]
        if not result:
            lines += ["Not run yet.", ""]
            continue
        failures = analysis.explain(name, result.get("failures", []))
        systems = result.get("systems") or {}
        if result["status"] != "ok":
            lines += [f"**{result['status'].upper()}**: {result.get('reason', '')}", ""]
        if systems:
            lines += [f"n = {result['n']}. Source: `{result['file']}`.", ""]
            if note := NOTES.get(name):
                lines += [note, ""]
            lines += globals()[name](systems)
            for system, v in systems.items():
                speed.append(performance_row(name, system, v["performance"], v.get("latency_scope")))
                if older := v.get("performance_older_code"):
                    speed.append(performance_row(name, system, older, "older code, before the latency work"))
        if progress := result.get("progress"):
            lines += ["Progress, out of every question (a baseline is reported only once it is complete):", ""]
            lines += table(
                ["system", "graded", "answered, waiting for the judge", "not asked yet", "asked on older gold memory"],
                [[mode, f"{p['graded']} of {p['of']}", p["waiting_for_judge"], p["not_predicted"],
                  p["predicted_on_older_gold_memory"]] for mode, p in progress.items()],
            )
        if systems:
            write_failures(name, failures)
            if groups := analysis.grouped(name, failures):
                lines += ["Main causes of failure in the system we ship:", ""]
                lines += table(["cause", "count", "planned fix"], [[c, n, fix] for c, n, fix in groups[:6]])

    lines += interim_sections(speed)
    lines += a4_qa_section(speed)
    lines += ["## System: latency, cost, failures", ""]
    lines += [
        "Latency is provider and tool time per request, without rate-limit waits. Tools ran from Pakistan",
        "against a database in Singapore (about 190 ms a round trip), so they are faster on Render. Cost is",
        "the paid-tier price of the logged tokens, the same values as the `calls` table.",
        "",
    ]
    lines += table(["component", "system", "p50", "p95", "cost / request", "failed requests", "measured on"], speed)
    if others := predictions.other_models():
        lines += ["## Stored predictions on other models (not in any number above)", ""]
        lines += table(["component, system and model", "predictions"], [[k, v] for k, v in others.items()])
    if functional := common.latest("functional"):
        lines += [f"Functional test pass rate: **{counted(functional['pass_rate'])}** (`{functional['file']}`).", ""]
    (common.RESULTS / "results.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    common.say("wrote results.md")


def a4_qa_section(speed: list) -> list[str]:
    """The A4 re-run of the shipped agent on its current prompt (D94), beside the complete A3 run above."""
    found = common.latest("a4_qa")
    if not found or not found.get("systems"):
        return []
    lines = ["## Q&A, A4 re-run: the agent on its current prompt", ""]
    if found["status"] != "ok":
        lines += [f"**{found['status'].upper()}**: {found.get('reason', '')}", ""]
    lines += [f"n = {found['n']}. Source: `{found['file']}`. {found.get('scope', '')}".strip(), ""]
    lines += qa(found["systems"])
    for system, v in found["systems"].items():
        speed.append(performance_row("qa (A4 re-run)", system, v["performance"], v.get("latency_scope")))
    return lines


def interim_sections(speed: list) -> list[str]:
    lines = []
    for name in INTERIM:
        if (common.latest(name) or {}).get("systems"):
            continue  # the shipped model has results now
        if not (found := common.latest(f"interim_{name}")) or not found.get("systems"):
            continue
        model, systems = found["models"]["llm"], found["systems"]
        lines += [f"## Interim, other model: {TITLES[name]}", ""]
        lines += [
            f"> **Not results of the shipped system.** Run on `{model}`, with the same prompts and code, because",
            "> the shipped model's daily free quota was used up (BLOCKERS.md, B2). Kept apart on purpose. They",
            "> disappear from here once `run_eval.py` has results on the shipped model.",
            "",
            f"n = {found['n']}. Source: `{found['file']}`. {found.get('scope', '')} {found.get('reason', '')}".strip(),
            "",
        ]
        lines += globals()[name](systems)
        failures = analysis.explain(name, found.get("failures", []))
        write_failures(name, failures, prefix="interim_")
        if groups := analysis.grouped(name, failures):
            lines += table(["cause", "count", "planned fix"], [[c, n, fix] for c, n, fix in groups[:6]])
        speed += [
            performance_row(f"{name} (interim, {model})", system, v["performance"]) for system, v in systems.items()
        ]
    return lines


def write_failures(name: str, failures: list[dict], prefix: str = "") -> None:
    columns = ["cause", "planned_fix", "system", "id", "kind", "expected", "got", "detail"]
    with (common.RESULTS / f"failures_{prefix}{name}.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(failures, key=lambda f: (f["cause"], f["system"], f["id"])))
