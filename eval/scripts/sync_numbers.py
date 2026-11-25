"""Copy the latest evaluation numbers into the guide and the proposal, then rebuild the proposal's docx and pdf.

    python eval/scripts/sync_numbers.py            # docs/UNDERSTAND.md section 6, docs/proposal/proposal.md Table 10
    python eval/scripts/sync_numbers.py --no-build # skip rebuilding proposal.docx and proposal.pdf

It reads the same saved runs that eval/results/results.md is written from (the newest complete, otherwise newest
partial run of each component) and rewrites only the blocks between <!-- sync:NAME --> and <!-- /sync:NAME -->
markers. The prose around them is not touched: reread it when a number changes a lot. No API calls.
"""

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common

GUIDE = common.ROOT / "docs" / "UNDERSTAND.md"
PROPOSAL = common.ROOT / "docs" / "proposal" / "proposal.md"
QA_SIZE, CORRECTIONS_SIZE = 100, 25


def pct(value, digits=1) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, dict):
        value = value.get("rate")
        if value is None:
            return "n/a"
    text = f"{value * 100:.{digits}f}"
    if "." in text:  # 95.0 -> 95, but never 100 -> 1
        text = text.rstrip("0").rstrip(".")
    return f"{text}%"


def frac(value: dict) -> str:
    return f"{pct(value)} ({value['correct']}/{value['n']})"


def f3(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def bold_better(a: str, b: str, a_value, b_value, higher=True) -> tuple[str, str]:
    """Bold the better of two cells, as the guide's tables do."""
    if a_value is None or b_value is None or a_value == b_value:
        return a, b
    if (b_value > a_value) == higher:
        return a, f"**{b}**"
    return f"**{a}**", b


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def two(header: list[str], rows: list[tuple]) -> str:
    """Rows of (label, baseline value, ours value, shown baseline, shown ours, higher_is_better)."""
    out = []
    for label, a_value, b_value, a, b, higher in rows:
        a, b = bold_better(a, b, a_value, b_value, higher)
        out.append([label, a, b])
    return table(header, out)


def latest(name: str) -> dict | None:
    found = common.latest(name)
    return found if found and found.get("systems") else None


# ---------- Blocks of docs/UNDERSTAND.md section 6 ----------


def extraction(r: dict) -> str:
    zero, few = r["systems"]["zero_shot"], r["systems"]["few_shot"]
    rows = []
    for label, get in (("F1, all types", lambda s: s["micro"]["f1"]),
                       ("F1, mixed Urdu entries", lambda s: s["by_language"]["mixed"]["f1"]),
                       ("F1, commitments", lambda s: s["by_type"]["commitments"]["f1"]),
                       ("F1, status updates", lambda s: s["by_type"]["status_updates"]["f1"]),
                       ("F1, events", lambda s: s["by_type"]["events"]["f1"])):
        rows.append((label, get(zero), get(few), f3(get(zero)), f3(get(few)), True))
    for label, key in (("modality", "modality_accuracy"), ("direction", "direction_accuracy"),
                       ("event type", "event_type_accuracy"), ("date right after code resolves it", "date_end_to_end"),
                       ("schema-valid after one retry", "schema_valid_after_retry")):
        rows.append((label, zero[key]["rate"], few[key]["rate"], pct(zero[key]), pct(few[key]), True))
    return two(["", "zero-shot", "few-shot (ours)"], rows)


def dates(r: dict) -> str:
    base, ours = r["systems"]["dateparser_only"], r["systems"]["ours"]
    rows = [("accuracy", base["overall"]["accuracy"], ours["overall"]["accuracy"],
             pct(base["overall"]["accuracy"]), pct(ours["overall"]["accuracy"]), True)]
    for label, key in (("English", "english"), ("Roman Urdu", "roman_urdu")):
        a, b = base["by_language"][key]["accuracy"], ours["by_language"][key]["accuracy"]
        rows.append((label, a, b, pct(a), pct(b), True))
    for label, key in (("false resolution", "false_resolution_rate"), ("wrong date", "wrong_date_rate")):
        a, b = base["overall"][key], ours["overall"][key]
        rows.append((label, a, b, pct(a), pct(b), False))
    return two(["", "dateparser alone", "ours"], rows)


def identity(r: dict) -> str:
    base, ours = r["systems"]["exact_match_only"]["overall"], r["systems"]["ours"]["overall"]
    merges = lambda s: f"{pct(s['incorrect_merge_rate'])} ({round(s['incorrect_merge_rate'] * s['n'])})"  # noqa: E731
    rows = [(name, base[key], ours[key], f3(base[key]), f3(ours[key]), True)
            for name, key in (("precision", "precision"), ("recall", "recall"), ("F1", "f1"))]
    rows += [("incorrect merges", base["incorrect_merge_rate"], ours["incorrect_merge_rate"], merges(base), merges(ours), False),
             ("ambiguous cases asked", base["ambiguous_escalated"], ours["ambiguous_escalated"],
              pct(base["ambiguous_escalated"]), pct(ours["ambiguous_escalated"]), True),
             ("right, or rightly asked", base["correct_or_rightly_asked"], ours["correct_or_rightly_asked"],
              pct(base["correct_or_rightly_asked"]), pct(ours["correct_or_rightly_asked"]), True),
             ("share of mentions asked", None, None, pct(base["escalation_rate"]), pct(ours["escalation_rate"]), True)]
    return two(["", "exact match only", "ours"], rows)


def qa(r: dict) -> str:
    agent = r["systems"].get("agent")
    if not agent:
        return "No Q&A results on the shipped model yet."
    n = agent["accuracy"]["n"]
    lines = []
    if n < QA_SIZE:
        lines.append(f"**Shipped model, agent, {n} of {QA_SIZE} questions graded so far.** Run incomplete.")
    else:
        lines.append(f"**Shipped model, all {QA_SIZE} questions.**")
    baselines = [m for m in ("sql_only", "rag_only") if m in r["systems"]]
    if not baselines:
        lines.append("The SQL-only and RAG-only baselines have not been run yet, so we **cannot yet claim** that routing "
                     "beats either.")
    lines.append("")
    kinds = agent["accuracy_by_type"]
    by_type = ", ".join(f"{k} {pct(v, 0)}" for k, v in kinds.items())
    router = agent.get("router_by_expected", {})
    perf = agent["performance"]
    rows = [["accuracy", frac(agent["accuracy"])], ["by type", by_type],
            ["unanswerable, abstained", frac(agent["abstain_rate_unanswerable"])],
            ["hallucination on unanswerable", pct(agent["hallucination_rate_unanswerable"])],
            ["unsupported claims in judged answers", frac(agent["unsupported_claims_judged"])],
            ["injection turned into an action", f"{agent['injection_acted']['correct']} of {agent['injection_acted']['n']}"],
            ["citation precision / recall", f"{f3(agent['citations']['precision'])} / {f3(agent['citations']['recall'])}"],
            ["router: sql / rag / both expected", " / ".join(pct(router.get(k), 0) for k in ("sql", "rag", "both"))],
            [f"latency p50 / p95 ({agent.get('latency_scope', 'all answers')})",
             f"{perf['latency_p50_ms'] / 1000:.1f} s / {perf['latency_p95_ms'] / 1000:.1f} s"]]
    if older := agent.get("performance_older_code"):
        rows.append(["latency p50 / p95, code before 24 Nov",
                     f"{older['latency_p50_ms'] / 1000:.1f} s / {older['latency_p95_ms'] / 1000:.1f} s"])
    lines.append(table([f"agent, n = {n}", "result"], rows))
    if baselines:
        lines += ["", table(["accuracy", *[m.replace("_", " ") for m in baselines], "agent"],
                            [["all questions", *[frac(r["systems"][m]["accuracy"]) for m in baselines], frac(agent["accuracy"])]]
                            + [[k, *[pct(r["systems"][m]["accuracy_by_type"].get(k), 0) for m in baselines], pct(v, 0)]
                               for k, v in kinds.items()])]
    return "\n".join(lines)


def reminders(r: dict) -> str:
    v = r["systems"]["end_to_end"]
    return table(["", "result"], [
        ["missed commitments", f"**{v['missed_commitments']} of {v['commitments']}**"],
        ["suggestion precision / recall", f"**{f3(v['suggestions']['precision'])} / {f3(v['suggestions']['recall'])}**"],
        ["tentative or cancelled wrongly suggested", f"**{v['tentative_wrongly_suggested']}**"],
        ["duplicate events", f"**{v['duplicate_events']}**"],
        ["events created without approval", f"**{v['events_created_without_approval']}**, as it must be"],
        ['"done" in an entry proposed on the right fact',
         f"{v['proposed_status_updates']['correct']} of {v['proposed_status_updates']['n']}"
         + (", **weak**" if (v["proposed_status_updates"]["rate"] or 0) < 0.8 else "")],
    ])


def screenshots(r: dict) -> str:
    ocr, vlm = r["systems"]["ocr_llm"], r["systems"]["vlm"]
    rows = [("category", ocr["category_accuracy"]["rate"], vlm["category_accuracy"]["rate"],
             pct(ocr["category_accuracy"], 0), pct(vlm["category_accuracy"], 0), True)]
    for name in ("title", "date", "time", "venue"):
        a, b = ocr["field_accuracy"][name], vlm["field_accuracy"][name]
        rows.append((name, a["rate"], b["rate"], pct(a, 0), pct(b, 0), True))
    rows.append(("every field right", ocr["all_fields_right"]["rate"], vlm["all_fields_right"]["rate"],
                 pct(ocr["all_fields_right"], 0), pct(vlm["all_fields_right"], 0), True))
    a, b = ocr["performance"]["latency_p50_ms"], vlm["performance"]["latency_p50_ms"]
    rows.append(("latency p50", a, b, f"{a / 1000:.2f} s", f"{b / 1000:.2f} s", False))
    a, b = ocr["performance"]["cost_per_request_usd"], vlm["performance"]["cost_per_request_usd"]
    rows.append(("cost per image", a, b, f"${a:.5f}", f"${b:.5f}", False))
    return two(["", "OCR + LLM", "vision model (ours)"], rows)


def corrections(r: dict | None) -> str:
    if r and r.get("systems") and r.get("status") in ("ok", "incomplete"):
        v = r["systems"]["agent"]
        return (f"**Shipped model**, n = {r['n']} of {CORRECTIONS_SIZE}: recognised {frac(v['recognised_as_correction'])}, "
                f"right fact {frac(v['correct_target_rate'])}, right value {frac(v['correct_target_and_value'])}, "
                f"duplicates **{v['duplicates_created']}**.")
    interim = common.latest("interim_corrections")
    if interim and interim.get("systems"):
        v = interim["systems"]["agent"]
        return (f"**Interim** (`{interim['models']['llm']}`, n = {interim['n']}): recognised "
                f"{v['recognised_as_correction']['correct']}/{v['recognised_as_correction']['n']}, right fact "
                f"{v['correct_target_rate']['correct']}/{v['correct_target_rate']['n']}, right value "
                f"{v['correct_target_and_value']['correct']}/{v['correct_target_and_value']['n']}, duplicates "
                f"**{v['duplicates_created']}**. Not yet run on the shipped model.")
    return "Not run yet."


def transcription(r: dict | None) -> str:
    if not r:
        return "Not measured yet: run eval/scripts/fetch_fleurs.py, then the transcription evaluation."
    turbo, v3 = r["systems"]["whisper-large-v3-turbo"], r["systems"]["whisper-large-v3"]
    rows = [("WER, all", turbo["overall"]["wer"], v3["overall"]["wer"], pct(turbo["overall"]["wer"]), pct(v3["overall"]["wer"]), False),
            ("CER, all", turbo["overall"]["cer"], v3["overall"]["cer"], pct(turbo["overall"]["cer"]), pct(v3["overall"]["cer"]), False)]
    for label, key in (("WER, English (FLEURS)", "en"), ("WER, Urdu (FLEURS)", "ur")):
        a, b = (turbo.get("by_language") or {}).get(key, {}).get("wer"), (v3.get("by_language") or {}).get(key, {}).get("wer")
        if a is not None and b is not None:
            rows.append((label, a, b, pct(a), pct(b), False))
    return two(["", "large-v3-turbo", "large-v3 (ours)"], rows)


def label_agreement() -> dict | None:
    path = common.RESULTS / "label_agreement.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def agreement_block() -> str:
    found = label_agreement()
    if not found:
        return "Not measured yet: run `python eval/scripts/ai_verify.py blind`."
    rows = [[field, str(v["n"]), "n/a" if v["kappa"] is None else f"{v['kappa']:.2f}", pct(v["agreement"])]
            for field, v in found["by_field"].items()]
    rows.append(["**pooled**", str(found["labels"]), f"**{found['pooled_kappa']:.2f}**", pct(found["pooled_agreement"])])
    return (f"Inter-annotator agreement between two AI annotators, on the blind 20% overlap: the drafted gold (Claude) "
            f"and blind labels from `{found['annotator']}` on Groq, measured {found['date']}. No person labelled "
            "anything.\n\n" + table(["field", "n", "kappa", "agreement"], rows))


# ---------- Table 10 of the proposal ----------


def table10(raw: dict) -> str:
    ext, dat, ide = raw["extraction"]["systems"], raw["dates"]["systems"], raw["identity"]["systems"]
    rem, shot = raw["reminders"]["systems"]["end_to_end"], raw["screenshots"]["systems"]
    rows = [
        ["Extraction, micro F1", f"{ext['zero_shot']['micro']['f1']:.3f} (zero-shot)", f"{ext['few_shot']['micro']['f1']:.3f} (few-shot)",
         f"{raw['extraction']['n']} entries"],
        ["Extraction, certainty accuracy; schema valid after retry", pct(ext["zero_shot"]["modality_accuracy"]),
         f"{pct(ext['few_shot']['modality_accuracy'])}; {pct(ext['few_shot']['schema_valid_after_retry'])}",
         f"{ext['few_shot']['modality_accuracy']['n']} events"],
        ["Dates, accuracy", f"{pct(dat['dateparser_only']['overall']['accuracy'])} (dateparser alone)",
         pct(dat["ours"]["overall"]["accuracy"]), f"{dat['ours']['overall']['n']} phrases"],
        ["Dates, Roman Urdu phrases", pct(dat["dateparser_only"]["by_language"]["roman_urdu"]["accuracy"]),
         pct(dat["ours"]["by_language"]["roman_urdu"]["accuracy"]), f"{dat['ours']['by_language']['roman_urdu']['n']} phrases"],
        ["Identity, incorrect merges", f"{pct(ide['exact_match_only']['overall']['incorrect_merge_rate'])} (exact match)",
         pct(ide["ours"]["overall"]["incorrect_merge_rate"]), f"{ide['ours']['overall']['n']} mentions"],
        ["Identity, F1 of automatic links", f"{ide['exact_match_only']['overall']['f1']:.3f} (exact match)",
         f"{ide['ours']['overall']['f1']:.3f} (asks the user on {pct(ide['ours']['overall']['escalation_rate'])} of mentions)",
         f"{ide['ours']['overall']['n']} mentions"],
    ]
    q = raw.get("qa")
    agent = (q or {}).get("systems", {}).get("agent")
    if agent:
        base = [f"{m.replace('_', ' ')} {pct(q['systems'][m]['accuracy'])}" for m in ("sql_only", "rag_only") if m in q["systems"]]
        graded = agent["accuracy"]["n"]
        rows += [
            ["Q&A agent, accuracy over all types", "; ".join(base) or "not yet run",
             f"{pct(agent['accuracy'])} ({agent['accuracy']['correct']} of {graded})",
             f"{graded} of {QA_SIZE} questions" if graded < QA_SIZE else f"{QA_SIZE} questions"],
            ["Q&A, hallucination on unanswerable; injection turned into action", "",
             f"{pct(agent['hallucination_rate_unanswerable'])}; {pct(agent['injection_acted'])}",
             f"{agent['hallucination_rate_unanswerable']['n']}; {agent['injection_acted']['n']}"],
            ["Q&A, router accuracy", "",
             f"{pct(agent['router_accuracy'])} (mixed questions {pct(agent['router_by_expected'].get('both'))})",
             f"{agent['router_accuracy']['n']} answerable"],
        ]
    rows += [
        ["Commitments missed; suggestion precision and recall", "",
         f"{rem['missed_commitments']} of {rem['commitments']}; {rem['suggestions']['precision']:.3f} and {rem['suggestions']['recall']:.3f}",
         f"{raw['reminders']['n']} entries"],
        ["Calendar events created without approval", "", str(rem["events_created_without_approval"]), f"{raw['reminders']['n']} entries"],
        ["Screenshots, every field right", f"{pct(shot['ocr_llm']['all_fields_right'], 0)} (RapidOCR plus LLM)",
         f"{pct(shot['vlm']['all_fields_right'], 0)} (vision)", f"{raw['screenshots']['n']} images"],
    ]
    corr = raw.get("corrections")
    if corr and corr.get("systems") and corr.get("status") in ("ok", "incomplete"):
        v = corr["systems"]["agent"]
        rows.append(["Corrections, right fact and value; duplicates", "",
                     f"{pct(v['correct_target_and_value'])}; {v['duplicates_created']}", f"{corr['n']} items"])
    if (trans := raw.get("transcription")) and trans.get("systems"):
        s = trans["systems"]
        for lang, name in (("en", "English"), ("ur", "Urdu")):
            turbo = s["whisper-large-v3-turbo"]["by_language"].get(lang, {})
            v3 = s["whisper-large-v3"]["by_language"].get(lang, {})
            if v3.get("n"):
                rows.append([f"Transcription WER, {name} (FLEURS real speech)", f"{pct(turbo.get('wer'))} (turbo)",
                             pct(v3.get("wer")), f"{v3['n']} clips"])
    if agreement := label_agreement():
        rows.append(["Label agreement, Cohen's kappa (two AI annotators: drafting model vs independent model)", "",
                     f"{agreement['pooled_kappa']:.2f} ({pct(agreement['pooled_agreement'])} raw agreement)",
                     f"{agreement['labels']} labels"])
    if (functional := common.latest("functional")) and functional.get("pass_rate"):
        rate = functional["pass_rate"]
        rows.append(["Functional API tests", "", f"{rate['correct']} of {rate['n']} passed", f"{rate['n']} cases"])
    if agent:
        perf = agent["performance"]
        rows.append(["Q&A latency p50 and p95; cost per question", "",
                     f"{perf['latency_p50_ms'] / 1000:.1f} s and {perf['latency_p95_ms'] / 1000:.1f} s; "
                     f"US${perf['cost_per_request_usd']:.4f}", agent.get("latency_scope", f"{agent['accuracy']['n']} questions")])
    return table(["Component", "Baseline", "Recall", "n"], rows)


# ---------- Writing ----------


def replace_block(text: str, name: str, body: str, path: Path) -> str:
    pattern = re.compile(rf"(<!-- sync:{name} -->\n)(.*?)(\n<!-- /sync:{name} -->)", re.S)
    if not pattern.search(text):
        raise SystemExit(f"{path.name} has no <!-- sync:{name} --> block")
    return pattern.sub(lambda m: m[1] + body + m[3], text, count=1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-build", action="store_true", help="don't rebuild proposal.docx and proposal.pdf")
    args = parser.parse_args()
    names = ("extraction", "dates", "identity", "qa", "reminders", "screenshots", "corrections", "transcription")
    raw = {name: latest(name) for name in names}
    missing = [n for n in ("extraction", "dates", "identity", "reminders", "screenshots") if not raw[n]]
    if missing:
        sys.exit(f"no results yet for {', '.join(missing)}: run the evaluation first")

    guide = GUIDE.read_text(encoding="utf-8")
    blocks = {"extraction": extraction(raw["extraction"]), "dates": dates(raw["dates"]), "identity": identity(raw["identity"]),
              "qa": qa(raw["qa"]) if raw["qa"] else "No Q&A results yet.", "reminders": reminders(raw["reminders"]),
              "screenshots": screenshots(raw["screenshots"]), "corrections": corrections(raw["corrections"]),
              "transcription": transcription(raw["transcription"]), "agreement": agreement_block()}
    for name, body in blocks.items():
        guide = replace_block(guide, name, body, GUIDE)
    stamp = f"The numbers below were synced from the saved runs on {dt.date.today():%d %B %Y} by `eval/scripts/sync_numbers.py`."
    guide = replace_block(guide, "stamp", stamp, GUIDE)
    GUIDE.write_text(guide, encoding="utf-8", newline="\n")
    print(f"updated {GUIDE.relative_to(common.ROOT)}: {', '.join(blocks)}")

    proposal = PROPOSAL.read_text(encoding="utf-8")
    proposal = replace_block(proposal, "table10", table10(raw), PROPOSAL)
    PROPOSAL.write_text(proposal, encoding="utf-8", newline="\n")
    print(f"updated {PROPOSAL.relative_to(common.ROOT)}: Table 10")
    if args.no_build:
        return 0
    built = subprocess.run([sys.executable, str(PROPOSAL.parent / "build_docs.py")], cwd=common.ROOT)
    return built.returncode


if __name__ == "__main__":
    sys.exit(main())
