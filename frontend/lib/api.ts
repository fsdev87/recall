// Typed client for the Recall API. Mirrors backend/app/schemas.py.

const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type EntryStatus = "pending" | "done" | "needs_review" | "failed";

export interface PersonRef {
  id: number;
  canonical_name: string;
}

interface Fact {
  id: number;
  entry_id: number;
  source_span: string;
  created_at: string;
}

export interface Place extends Fact {
  name: string;
  note: string | null;
  recommended_by: PersonRef | null;
}

export interface MemoryEvent extends Fact {
  description: string;
  /** YYYY-MM-DD. Don't pass it to new Date(): that shifts the day by timezone. */
  event_date: string | null;
  date_phrase: string | null;
  place: Place | null;
  people: PersonRef[];
}

/** A promise the user made (named to avoid clashing with the built-in Promise). */
export interface PromiseFact extends Fact {
  description: string;
  to_person: PersonRef | null;
  due_date: string | null;
  date_phrase: string | null;
  status: "open" | "done";
  calendar_event_id: string | null;
}

export interface Wish extends Fact {
  person: PersonRef;
  item: string;
}

export interface Birthday extends Fact {
  person: PersonRef;
  month: number;
  day: number;
  calendar_event_id: string | null;
}

export interface Entry {
  id: number;
  recorded_at: string;
  created_at: string;
  audio_path: string | null;
  transcript: string | null;
  status: EntryStatus;
  prompt_version: string | null;
  model: string | null;
  events: MemoryEvent[];
  places: Place[];
  promises: PromiseFact[];
  wishes: Wish[];
  birthdays: Birthday[];
}

export interface Citation {
  entry_id: number;
  recorded_at: string;
  excerpt: string;
}

export interface Answer {
  /** Contains inline markers such as [entry:12]. */
  answer: string;
  citations: Citation[];
  tools_used: string[];
}

export interface Person extends PersonRef {
  aliases: string[];
}

export interface PersonDetail extends Person {
  last_seen: string | null;
  birthday: Birthday | null;
  events: MemoryEvent[];
  promises: PromiseFact[];
  wishes: Wish[];
  recommended_places: Place[];
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const message = typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function health(): Promise<{ status: string }> {
  return request("/health");
}

/**
 * Upload a recording. This takes several seconds, and a 201 can still carry
 * status "failed" or "needs_review", so check `status` on the result.
 */
export function createEntry(audio: Blob, recordedAt?: Date): Promise<Entry> {
  const form = new FormData();
  form.append("audio", audio);
  if (recordedAt) form.append("recorded_at", recordedAt.toISOString());
  return request("/entries", { method: "POST", body: form });
}

export function createTextEntry(text: string, recordedAt?: Date): Promise<Entry> {
  return postJson("/entries/text", { text, recorded_at: recordedAt?.toISOString() });
}

export function listEntries(limit = 50, offset = 0): Promise<Entry[]> {
  return request(`/entries?limit=${limit}&offset=${offset}`);
}

export function getEntry(id: number): Promise<Entry> {
  return request(`/entries/${id}`);
}

export function deleteEntry(id: number): Promise<void> {
  return request(`/entries/${id}`, { method: "DELETE" });
}

export function ask(question: string): Promise<Answer> {
  return postJson("/ask", { question });
}

export function listPeople(): Promise<Person[]> {
  return request("/people");
}

export function getPerson(id: number): Promise<PersonDetail> {
  return request(`/people/${id}`);
}
