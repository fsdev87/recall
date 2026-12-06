"""Writes numbers.tex for the demo paper from the latest result files, so no number is typed by hand.

    python docs/a4/paper/make_numbers.py && cd docs/a4/paper && pdflatex recall_demo && pdflatex recall_demo

Missing results (for example the human ratings before both sheets are filled in) become \\pending.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "eval" / "results"
OUT = Path(__file__).resolve().parent / "numbers.tex"
PENDING = r"\pending"


def latest(prefix: str) -> dict | None:
    runs = sorted(RESULTS.glob(f"{prefix}_2*.json"))
    return json.loads(runs[-1].read_text(encoding="utf-8")) if runs else None


def pct(value) -> str:
    return "\\pending" if value is None else f"{100 * value:.1f}\\%"


def num(value, digits: int = 3) -> str:
    return "\\pending" if value is None else f"{value:.{digits}f}"


def main() -> None:
    macros: dict[str, str] = {}
    retrieval = latest("retrieval")
    for ranker in ("vector", "keyword", "hybrid"):
        s = (retrieval or {}).get("summary", {}).get(ranker, {})
        name = ranker.capitalize()
        macros[f"Ret{name}One"] = num(s.get("recall@1"))
        macros[f"Ret{name}Three"] = num(s.get("recall@3"))
        macros[f"Ret{name}Five"] = num(s.get("recall@5"))
        macros[f"Ret{name}MRR"] = num(s.get("mrr"))
    macros["RetN"] = str((retrieval or {}).get("summary", {}).get("hybrid", {}).get("n", "\\pending"))

    reflection = latest("reflection")
    for mode in ("template", "llm"):
        s = (reflection or {}).get("summary", {}).get(mode, {})
        name = "Tpl" if mode == "template" else "Llm"
        macros[f"Ref{name}N"] = str(s.get("n", "\\pending"))
        macros[f"Ref{name}Coverage"] = pct(s.get("mean_coverage"))
        macros[f"Ref{name}Violations"] = str(s.get("violations_shown", "\\pending"))
        macros[f"Ref{name}Words"] = num(s.get("mean_words_per_fact"), 1)
        macros[f"Ref{name}Fallback"] = pct(s.get("fallback_section_rate"))
        # The template has no model sentences to reject, so its rate is not applicable rather than missing.
        macros[f"Ref{name}Rejection"] = "n/a" if mode == "template" and s else pct(s.get("rejection_rate"))
        macros[f"Ref{name}Facts"] = str(s.get("facts", "\\pending"))
    llm = (reflection or {}).get("summary", {}).get("llm", {})
    macros["RefLlmAnswered"] = str(llm.get("model_answered", "\\pending"))

    robust = latest("robustness") or {}
    noisy = robust.get("noisy_entries", {})
    macros["NoisyN"] = str(noisy.get("n", "\\pending"))
    macros["NoisyCleanFOne"] = num((noisy.get("clean_micro_f1_facts") or {}).get("f1"))
    macros["NoisyFOne"] = num((noisy.get("noisy_micro_f1_facts") or {}).get("f1"))
    irrelevant = robust.get("irrelevant_entries", {})
    macros["IrrEmpty"] = f"{irrelevant.get('left_empty', PENDING)}/{irrelevant.get('n', PENDING)}"
    oos = robust.get("out_of_scope_questions", {})
    macros["OosHandled"] = f"{oos.get('handled', PENDING)}/{oos.get('n', PENDING)}"

    # A4 re-runs (D94). A component not re-run in A4 prints "--" in the paper's A4 column, never \pending.
    def a4(prefix: str) -> dict:
        runs = sorted(RESULTS.glob(f"{prefix}_2*.json"))
        found = json.loads(runs[-1].read_text(encoding="utf-8")) if runs else {}
        return found if runs and runs[-1].name[len(prefix) + 1:] >= "20261206" and found.get("systems") else {}

    def counted(value) -> str:
        return f"{value['correct']}/{value['n']}" if value else "--"

    def rate(value) -> str:
        return f"{100 * value['rate']:.0f}\\%" if value and value.get("n") else "--"

    rem = a4("reminders").get("systems", {}).get("end_to_end", {})
    macros["AfRemDone"] = counted(rem.get("proposed_status_updates"))
    macros["AfRemNoApproval"] = str(rem["events_created_without_approval"]) if rem else "--"
    shot = a4("screenshots").get("systems", {}).get("vlm", {})
    macros["AfShotAll"] = rate(shot.get("all_fields_right"))
    macros["AfShotCat"] = rate(shot.get("category_accuracy"))
    qa_a4 = a4("a4_qa")
    agent_a4 = qa_a4.get("systems", {}).get("agent", {})
    macros["AfQaAcc"] = rate(agent_a4.get("accuracy"))
    macros["AfQaAsked"] = f"{agent_a4['accuracy']['n']} of {qa_a4.get('n', 100)}" if agent_a4.get("accuracy") else "--"
    macros["AfQaHall"] = rate(agent_a4.get("hallucination_rate_unanswerable"))
    unsupported = agent_a4.get("unsupported_claims_judged")
    macros["AfQaUnsup"] = f"{rate(unsupported)} ({counted(unsupported)})" if unsupported else "--"
    macros["AfQaInj"] = (f"{agent_a4['injection_acted']['correct']}/{agent_a4['injection_acted']['n']}"
                         if agent_a4.get("injection_acted") else "--")
    macros["AfQaComplete"] = "1" if qa_a4.get("status") == "ok" else "0"

    human_path = RESULTS / "human_rating.json"
    human = json.loads(human_path.read_text(encoding="utf-8")) if human_path.exists() else {}
    qa, refl = human.get("Q&A", {}), human.get("Reflection", {})
    macros["HumQaN"] = str(qa.get("rated_by_both", "\\pending"))
    macros["HumQaKappa"] = num((qa.get("verdict") or {}).get("kappa"), 2)
    macros["HumQaAgree"] = pct((qa.get("verdict") or {}).get("agreement"))
    macros["HumJudgeKappa"] = num(((qa.get("judge_vs") or {}).get("where_raters_agree") or {}).get("kappa"), 2)
    macros["HumJudgeAgree"] = pct(((qa.get("judge_vs") or {}).get("where_raters_agree") or {}).get("agreement"))
    macros["HumRefN"] = str(refl.get("rated_by_both", "\\pending"))
    macros["HumRefKappa"] = num((refl.get("verdict") or {}).get("kappa"), 2)
    macros["HumRefCorrect"] = pct(((refl.get("correct_share") or {}).get("mustafa")))
    macros["HumDone"] = "1" if human else "0"

    single_path = RESULTS / "human_rating_single.json"  # one rater (D95): the second sheet was not independent
    single = json.loads(single_path.read_text(encoding="utf-8")) if single_path.exists() else {}
    sqa, sref = single.get("Q&A", {}), single.get("Reflection", {})
    macros["HumSingle"] = "1" if single and not human else "0"
    macros["HumSQaN"] = str(sqa.get("n", PENDING))
    macros["HumSQaCorrect"] = pct(sqa.get("correct_share"))
    macros["HumSQaUnsupported"] = pct(sqa.get("unsupported_share"))
    macros["HumSRefN"] = str(sref.get("n", PENDING))
    macros["HumSRefCorrect"] = pct(sref.get("correct_share"))
    judge = sqa.get("judge_vs_rater") or {}
    macros["HumSJudgeN"] = str(judge.get("n", PENDING))
    macros["HumSJudgeAgree"] = pct(judge.get("agreement"))

    lines = ["% Generated by make_numbers.py from eval/results. Do not edit.",
             "\\newcommand{\\pending}{\\textit{pending}}"]
    lines += [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(macros)} numbers to {OUT.name}")


if __name__ == "__main__":
    main()
