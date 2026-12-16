"use client";

import Link from "next/link";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { type Answer, type AnswerType, ask, type AskMode, type Correction, type PersonRef } from "@/lib/api";
import { formatDateTime, personName } from "@/lib/format";
import { CorrectionCard } from "@/components/cards";
import { Badge, Button, Card, ErrorState, PageHeader, Spinner, type Tone, inputClass } from "@/components/ui";

interface Turn {
  id: number;
  question: string;
  mode: AskMode;
  answer?: Answer;
  error?: unknown;
}

const EXAMPLES = [
  "When did I last see Ali?",
  "How many times did I meet Hamza this month?",
  "What do I owe people right now?",
  "When is Ayesha's birthday?",
  "What did we talk about at the café?",
  "That meeting was on Wednesday, not Tuesday",
];

const STYLES: Record<AnswerType, { label: string; tone: Tone; border: string }> = {
  full: { label: "Answer", tone: "green", border: "border-ink-200" },
  partial: { label: "Partial answer", tone: "amber", border: "border-amber-300" },
  unknown: { label: "Not in your entries", tone: "gray", border: "border-ink-300 border-dashed" },
  conflict: { label: "Your entries disagree", tone: "red", border: "border-red-300" },
  clarify: { label: "Which one?", tone: "indigo", border: "border-brand-300" },
  correction_proposed: { label: "Correction proposed", tone: "blue", border: "border-sky-300" },
};

/** Turns [entry:12] markers into small links to the cited entry. */
function withCitationLinks(text: string): ReactNode {
  const parts = text.split(/(\[entry:\d+\])/g);
  return parts.map((part, index) => {
    const match = /^\[entry:(\d+)\]$/.exec(part);
    if (!match) return <Fragment key={index}>{part}</Fragment>;
    return (
      <Link
        key={index}
        href={`/entries/${match[1]}`}
        className="mx-0.5 inline-block rounded bg-brand-50 px-1 align-baseline text-xs font-medium text-brand-700 hover:bg-brand-100"
      >
        #{match[1]}
      </Link>
    );
  });
}

/** Rewrites the question with the chosen person, e.g. "Hamza" -> "Hamza (cousin)". */
function clarified(question: string, option: PersonRef): string {
  const label = personName(option);
  for (const name of [option.display_name, option.display_name.split(" ")[0]]) {
    const pattern = new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`, "i");
    if (pattern.test(question)) return question.replace(pattern, label);
  }
  return `${question} (I mean ${label})`;
}

const SLOW_AFTER_MS = 25_000;

/** The free AI tier sometimes retries for a minute or more. Say so, so nobody resends the question. */
function Waiting() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div
      className={`flex items-center gap-3 rounded-lg border px-4 py-3 text-sm ${slow ? "border-amber-200 bg-amber-50 text-amber-900" : "border-ink-200 bg-white text-ink-500"}`}
      role="status"
    >
      <Spinner />
      {slow
        ? "The AI service is slow right now, still working. Please don't send it again."
        : "Looking through your memory. This usually takes 5 to 20 seconds."}
    </div>
  );
}

const CORRECTION_LABELS: Record<string, string> = { applied: "Correction applied", dismissed: "Correction dismissed" };

function AnswerCard({
  turn,
  onClarify,
  onCorrection,
}: {
  turn: Turn;
  onClarify: (text: string) => void;
  onCorrection: (correction: Correction) => void;
}) {
  const answer = turn.answer;
  if (turn.error) return <ErrorState error={turn.error} />;
  if (!answer) return <Waiting />;
  const base = STYLES[answer.answer_type];
  const decided = answer.correction ? CORRECTION_LABELS[answer.correction.status] : undefined;
  const style = decided ? { ...base, label: decided, tone: (answer.correction?.status === "applied" ? "green" : "gray") as Tone } : base;

  return (
    <div className={`rounded-lg border-2 bg-white p-4 sm:p-5 ${style.border}`}>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <Badge tone={style.tone}>{style.label}</Badge>
        {answer.intent !== "question" && <Badge>{answer.intent.replace("_", " ")}</Badge>}
      </div>

      <p className="whitespace-pre-wrap text-lg leading-relaxed text-ink-900" dir="auto">{withCitationLinks(answer.answer)}</p>

      {answer.answer_type === "clarify" && answer.options.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {answer.options.map((option) => (
            <Button key={option.id} size="sm" onClick={() => onClarify(clarified(turn.question, option))}>
              {personName(option)}
            </Button>
          ))}
        </div>
      )}

      {answer.answer_type === "correction_proposed" && answer.correction && (
        <div className="mt-3">
          <CorrectionCard correction={answer.correction} onChange={onCorrection} />
        </div>
      )}

      {answer.citations.length > 0 && (
        <div className="mt-4">
          <p className="mb-2 text-sm font-extrabold text-ink-900">Sources</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {answer.citations.map((citation) => (
              <Link key={citation.entry_id} href={`/entries/${citation.entry_id}`} className="block">
                <Card className="h-full p-3 hover:border-brand-300">
                  <p className="text-xs text-ink-500">
                    Entry #{citation.entry_id} · {formatDateTime(citation.recorded_at)}
                  </p>
                  <p className="mt-1 line-clamp-3 text-sm text-ink-700">&ldquo;{citation.snippet}&rdquo;</p>
                </Card>
              </Link>
            ))}
          </div>
        </div>
      )}

      <p className="mt-3 text-xs text-ink-400">
        {turn.mode !== "agent" && `${turn.mode} · `}route {answer.route}
        {answer.tools_used.length > 0 && ` · ${answer.tools_used.join(", ")}`} · {(answer.latency_ms / 1000).toFixed(1)} s
      </p>
    </div>
  );
}

export default function AskPage() {
  const [text, setText] = useState("");
  const [mode, setMode] = useState<AskMode>("agent");
  const [turns, setTurns] = useState<Turn[]>([]);
  const nextId = useRef(1);
  const bottom = useRef<HTMLDivElement>(null);
  const pending = turns.some((t) => !t.answer && !t.error);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function send(question: string) {
    const trimmed = question.trim();
    if (!trimmed || pending) return;
    const id = nextId.current++;
    setTurns((t) => [...t, { id, question: trimmed, mode }]);
    setText("");
    try {
      const answer = await ask(trimmed, mode);
      setTurns((t) => t.map((turn) => (turn.id === id ? { ...turn, answer } : turn)));
    } catch (error) {
      setTurns((t) => t.map((turn) => (turn.id === id ? { ...turn, error } : turn)));
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Ask"
        subtitle="Ask about your life, or correct something. Answers only use confirmed entries and always show their sources."
      />

      {turns.length === 0 && (
        <div className="mb-6 grid gap-2 sm:grid-cols-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => setText(example)}
              className="rounded-lg border border-ink-200 bg-white px-4 py-3 text-left text-[15px] font-semibold text-ink-800 transition-colors hover:border-brand-500 hover:bg-brand-50"
            >
              {example}
            </button>
          ))}
        </div>
      )}

      <div className="space-y-5">
        {turns.map((turn) => (
          <div key={turn.id} className="space-y-2">
            <div className="flex justify-end">
              <p className="max-w-[85%] rounded-lg rounded-br-sm bg-brand-800 px-4 py-2.5 text-[15px] font-semibold text-white" dir="auto">
                {turn.question}
              </p>
            </div>
            <AnswerCard
              turn={turn}
              onClarify={(question) => void send(question)}
              onCorrection={(correction) =>
                setTurns((all) =>
                  all.map((t) => (t.id === turn.id && t.answer ? { ...t, answer: { ...t.answer, correction } } : t)),
                )
              }
            />
          </div>
        ))}
        <div ref={bottom} />
      </div>

      <form
        className="sticky bottom-16 -mx-4 mt-6 border-t border-ink-200 bg-ink-50 px-4 py-3 sm:-mx-6 sm:px-6 lg:bottom-0"
        onSubmit={(event) => {
          event.preventDefault();
          void send(text);
        }}
      >
        <div className="flex gap-2">
          <input
            className={inputClass}
            placeholder="When did I last see Sara?"
            value={text}
            onChange={(event) => setText(event.target.value)}
            aria-label="Question or correction"
          />
          <Button type="submit" variant="primary" disabled={!text.trim() || pending} busy={pending}>
            Ask
          </Button>
        </div>
        <details className="mt-2 text-xs text-ink-500">
          <summary className="cursor-pointer">Answer mode</summary>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <select
              className={`${inputClass} w-auto py-1 text-xs`}
              value={mode}
              onChange={(event) => setMode(event.target.value as AskMode)}
              aria-label="Answer mode"
            >
              <option value="agent">Agent: chooses SQL tools or search (default)</option>
              <option value="sql_only">SQL tools only (baseline)</option>
              <option value="rag_only">Search only (baseline)</option>
            </select>
            <span>The baselines only answer questions, they never propose corrections.</span>
          </div>
        </details>
      </form>
    </div>
  );
}
