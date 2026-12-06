// Typed client for every endpoint in SPEC section 9.
//
// The types mirror backend/app/schemas.py.

const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// ---------- Enums ----------

export type EntryKind = "voice" | "text" | "screenshot";
export type EntryStatus = "processing" | "review" | "committed" | "failed";
export type FactType = "event" | "place" | "commitment" | "wish" | "important_date" | "screenshot_item";
export type FactStatus = "pending" | "confirmed" | "rejected" | "superseded";
export type ChangeReason = "extraction" | "user_edit" | "correction" | "entry_edit";
export type EventType = "meeting" | "occasion" | "other";
export type Modality = "happened" | "planned" | "tentative" | "cancelled";
export type Direction = "i_owe" | "owed_to_me";
export type CommitmentState = "open" | "done" | "cancelled";
export type DateKind = "birthday" | "anniversary" | "other";
export type ScreenshotCategory =
  | "event_poster"
  | "invitation"
  | "ticket"
  | "appointment"
  | "recipe"
  | "note"
  | "receipt"
  | "contact"
  | "other";
export type Resolution = "auto" | "user_confirmed" | "new_person" | "unresolved";
export type ConflictStatus = "open" | "resolved";
export type ConflictResolution = "a" | "b" | "both_valid" | "edited";
export type SuggestionAction = "create" | "update" | "delete";
export type SuggestionStatus = "suggested" | "approved" | "dismissed" | "created" | "failed" | "stale";
export type CorrectionStatus = "proposed" | "applied" | "dismissed";
export type AskMode = "agent" | "sql_only" | "rag_only";
export type Intent = "question" | "correction" | "status_update";
export type AnswerType = "full" | "partial" | "unknown" | "conflict" | "clarify" | "correction_proposed";
export type Route = "sql" | "rag" | "both";

/** YYYY-MM-DD. Don't pass it to new Date(): that shifts the day by timezone. */
export type IsoDate = string;
/** HH:MM:SS, local to the user. */
export type IsoTime = string;
/** An instant, with an offset. */
export type IsoDateTime = string;

// ---------- People and facts ----------

export interface PersonRef {
  id: number;
  display_name: string;
  disambiguator: string | null;
}

export interface FactBase {
  id: number;
  entry_id: number;
  source_span: string;
  status: FactStatus;
  version: number;
  supersedes_id: number | null;
  change_reason: ChangeReason | null;
  created_at: IsoDateTime;
  confirmed_at: IsoDateTime | null;
}

export interface Place extends FactBase {
  name: string;
  place_type: string | null;
  note: string | null;
  recommended_by: PersonRef | null;
}

export interface MemoryEvent extends FactBase {
  description: string;
  event_type: EventType;
  event_date: IsoDate | null;
  event_time: IsoTime | null;
  date_phrase: string | null;
  /** false: show "date unclear". */
  date_resolved: boolean;
  modality: Modality;
  place: Place | null;
  people: PersonRef[];
}

export interface Commitment extends FactBase {
  description: string;
  direction: Direction;
  counterpart: PersonRef | null;
  due_date: IsoDate | null;
  date_phrase: string | null;
  date_resolved: boolean;
  state: CommitmentState;
  completed_at: IsoDateTime | null;
  completed_by_entry_id: number | null;
}

export interface Wish extends FactBase {
  /** null until the name is resolved at review. */
  person: PersonRef | null;
  item: string;
  note: string | null;
}

export interface ImportantDate extends FactBase {
  person: PersonRef | null;
  kind: DateKind;
  month: number | null;
  day: number | null;
  year: number | null;
}

export interface ScreenshotItem extends FactBase {
  category: ScreenshotCategory;
  title: string | null;
  event_date: IsoDate | null;
  event_time: IsoTime | null;
  venue: string | null;
  fields: Record<string, unknown>;
}

export interface FactByType {
  event: MemoryEvent;
  place: Place;
  commitment: Commitment;
  wish: Wish;
  important_date: ImportantDate;
  screenshot_item: ScreenshotItem;
}

/** What may be changed on each fact type. */
export interface FactEditByType {
  event: Partial<
    Pick<MemoryEvent, "description" | "event_type" | "event_date" | "event_time" | "modality"> & {
      place_id: number | null;
      person_ids: number[];
    }
  >;
  place: Partial<Pick<Place, "name" | "place_type" | "note"> & { recommended_by_person_id: number | null }>;
  commitment: Partial<
    Pick<Commitment, "description" | "direction" | "due_date" | "state"> & { counterpart_person_id: number | null }
  >;
  wish: Partial<Pick<Wish, "item" | "note"> & { person_id: number }>;
  important_date: Partial<Pick<ImportantDate, "kind" | "month" | "day" | "year"> & { person_id: number }>;
  screenshot_item: Partial<Pick<ScreenshotItem, "category" | "title" | "event_date" | "event_time" | "venue">>;
}

// ---------- Entries and review ----------

export interface Candidate {
  person_id: number;
  display_name: string;
  disambiguator: string | null;
  relation: string | null;
  match: "exact" | "fuzzy";
  score: number;
}

export interface FactLink {
  type: Exclude<FactType, "screenshot_item">;
  id: number;
  role: "person" | "recommended_by" | "counterpart";
  /** true: two same-name people in one entry. Ask which one this fact is about. */
  shared: boolean;
}

export interface Mention {
  id: number;
  entry_id: number;
  surface_text: string;
  source_span: string;
  person_id: number | null;
  resolution: Resolution;
  candidates: { people: Candidate[]; facts: FactLink[]; relation_hint: string | null };
  score: number | null;
}

export interface Entry {
  id: number;
  kind: EntryKind;
  recorded_at: IsoDateTime;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
  audio_path: string | null;
  image_path: string | null;
  raw_text: string | null;
  status: EntryStatus;
  prompt_version: string | null;
  model: string | null;
  mentions: Mention[];
  events: MemoryEvent[];
  places: Place[];
  commitments: Commitment[];
  wishes: Wish[];
  important_dates: ImportantDate[];
  screenshot_items: ScreenshotItem[];
}

export interface FactKey {
  type: FactType;
  id: number;
}

export interface ReviewCandidate extends Candidate {
  last_seen: IsoDate | null;
  snippet: string | null;
}

export interface Review {
  entry: Entry;
  /** Paths on the API: wrap them with fileUrl(). */
  audio_url: string | null;
  image_url: string | null;
  mentions: (Omit<Mention, "candidates"> & {
    candidates: { people: ReviewCandidate[]; facts: FactLink[]; relation_hint: string | null };
  })[];
  date_resolutions: (FactKey & { phrase: string | null; date: IsoDate | null; resolved: boolean })[];
  will_suggest: FactKey[];
  /** Only after an entry edit. */
  diff: { added: FactKey[]; changed: FactKey[]; removed: FactKey[] } | null;
}

export type FactEdit = { [T in FactType]: { type: T; id: number; changes: FactEditByType[T] } }[FactType];

export type MentionDecision =
  | { mention_id: number; action: "link"; person_id: number; facts?: FactKey[] }
  | {
      mention_id: number;
      action: "new";
      /** Defaults to the name as spoken. */
      display_name?: string;
      /** Needed when the name is already taken. */
      disambiguator?: string | null;
      relation?: string | null;
      facts?: FactKey[];
    }
  /** Not a person to remember. */
  | { mention_id: number; action: "ignore" };

export interface CommitRequest {
  edits: FactEdit[];
  rejected: FactKey[];
  mention_decisions: MentionDecision[];
  /** After an entry edit: facts listed as removed that should stay. */
  keep: FactKey[];
}

// ---------- Ask, corrections ----------

export interface Citation {
  entry_id: number;
  recorded_at: IsoDateTime;
  snippet: string;
}

export interface Correction {
  id: number;
  input_text: string;
  fact_type: FactType;
  fact_id: number;
  field: string;
  old_value: unknown;
  new_value: unknown;
  status: CorrectionStatus;
  created_at: IsoDateTime;
}

export interface Answer {
  intent: Intent;
  /** Contains inline markers such as [entry:12]. */
  answer: string;
  answer_type: AnswerType;
  citations: Citation[];
  tools_used: string[];
  route: Route;
  latency_ms: number;
  correction: Correction | null;
  /** The picker's choices when answer_type is "clarify". Ask again with "Name (disambiguator)". */
  options: PersonRef[];
}

// ---------- People ----------

export interface Person extends PersonRef {
  relation: string | null;
  notes: string | null;
  aliases: string[];
}

export interface LastSeen {
  date: IsoDate;
  entry_id: number;
  date_is_recording_day: boolean;
}

export interface PersonDetail extends Person {
  last_seen: LastSeen | null;
  meetings_last_30_days: MemoryEvent[];
  important_dates: ImportantDate[];
  wishes: Wish[];
  open_commitments: Commitment[];
  recommended_places: Place[];
  recent_interactions: MemoryEvent[];
  /** Where the person is named. The split screen picks from these. */
  mentions: { id: number; entry_id: number; surface_text: string; source_span: string; recorded_at: IsoDateTime }[];
  /** F8 (A4): counted by code from confirmed facts. */
  overview: PersonOverview | null;
}

export interface PersonOverview {
  first_seen: IsoDate | null;
  times_met: number;
  entries_mentioning: number;
  meetings_by_month: { month: string; count: number }[];
  places_together: { name: string; count: number }[];
  seen_with: { id: number; display_name: string; disambiguator: string | null; count: number }[];
  upcoming_plans: MemoryEvent[];
  kept_commitments: Commitment[];
  next_important_date: { date: IsoDate; kind: string; days_until: number; entry_id: number } | null;
}

export type PersonEdit = Partial<Pick<Person, "display_name" | "disambiguator" | "relation" | "notes">> & {
  add_aliases?: string[];
};

export interface SplitRequest {
  mention_ids: number[];
  display_name: string;
  disambiguator?: string | null;
}

// ---------- Dashboard, conflicts, suggestions, settings ----------

export interface Dashboard {
  i_owe: Commitment[];
  owed_to_me: Commitment[];
  upcoming_events: MemoryEvent[];
  overdue: Commitment[];
  completed: Commitment[];
}

export type Conflict = {
  [T in FactType]: {
    id: number;
    fact_type: T;
    fact_a: FactByType[T];
    fact_b: FactByType[T];
    field: string;
    status: ConflictStatus;
    resolution: ConflictResolution | null;
    created_at: IsoDateTime;
    resolved_at: IsoDateTime | null;
  };
}[FactType];

export type ResolveRequest =
  | { resolution: Exclude<ConflictResolution, "edited"> }
  | { resolution: "edited"; edit: FactEdit };

export interface Suggestion {
  id: number;
  entry_id: number | null;
  source_fact_type: FactType;
  source_fact_id: number;
  action: SuggestionAction;
  title: string;
  start_date: IsoDate;
  start_time: IsoTime | null;
  all_day: boolean;
  recurrence: string | null;
  status: SuggestionStatus;
  calendar_event_id: string | null;
  created_at: IsoDateTime;
  decided_at: IsoDateTime | null;
}

export interface Anchor {
  id: number;
  name: string;
  aliases: string[];
  date: IsoDate | null;
}

export interface Inbox {
  entries: Entry[];
  conflicts: Conflict[];
  corrections: Correction[];
  suggestions: Suggestion[];
}

// ---------- Requests ----------

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }

  get notBuilt(): boolean {
    return this.status === 501;
  }
}

// ---------- Session (D89) ----------

const TOKEN_KEY = "recall.token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

/** Pages listen for this to send the user to /login. */
export const SIGNED_OUT_EVENT = "recall:signed-out";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getToken();
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  if (response.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/login")) {
    setToken(null);
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const message = typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

function send<T>(method: "POST" | "PATCH" | "PUT", path: string, body?: unknown): Promise<T> {
  if (body === undefined) return request<T>(path, { method });
  return request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

// Health

export function health(): Promise<{ status: string }> {
  return request("/health");
}

// Capture

/** Takes several seconds. A 201 can carry status "failed", so check it before opening review. */
export function createVoiceEntry(audio: Blob, recordedAt?: Date): Promise<Entry> {
  const form = new FormData();
  form.append("audio", audio);
  if (recordedAt) form.append("recorded_at", recordedAt.toISOString());
  return request("/entries/voice", { method: "POST", body: form });
}

export function createTextEntry(text: string, recordedAt?: Date): Promise<Entry> {
  return send("POST", "/entries/text", { text, recorded_at: recordedAt?.toISOString() });
}

/** PNG, JPEG or WebP, up to 10 MB. A 201 can carry status "failed", like a voice entry. */
export function createScreenshotEntry(image: Blob, recordedAt?: Date): Promise<Entry> {
  const form = new FormData();
  form.append("image", image);
  if (recordedAt) form.append("recorded_at", recordedAt.toISOString());
  return request("/entries/screenshot", { method: "POST", body: form });
}

// Entries

export function listEntries(options: { limit?: number; offset?: number } = {}): Promise<Entry[]> {
  return request(`/entries${query(options)}`);
}

export function getEntry(id: number): Promise<Entry> {
  return request(`/entries/${id}`);
}

/** Re-extracts and puts the entry back in review, with a diff. */
export function editEntry(id: number, rawText: string): Promise<Entry> {
  return send("PATCH", `/entries/${id}`, { raw_text: rawText });
}

export function deleteEntry(id: number): Promise<void> {
  return request(`/entries/${id}`, { method: "DELETE" });
}

/** Full URL for audio_url or image_url. <audio> and <img> cannot send headers, so the token rides along. */
export function fileUrl(path: string): string {
  const token = getToken();
  return token ? `${API_URL}${path}?token=${encodeURIComponent(token)}` : `${API_URL}${path}`;
}

// Review

export function getReview(entryId: number): Promise<Review> {
  return request(`/entries/${entryId}/review`);
}

/** B4 (A4): run a failed entry through its pipeline again. */
export function retryEntry(entryId: number): Promise<Entry> {
  return send("POST", `/entries/${entryId}/retry`, {});
}

/** F3 (A4): a model hint for an ambiguous name, checked by the API. It is shown, never applied. */
export interface IdentityHint {
  mention_id: number;
  person_id: number | null;
  display_name: string | null;
  evidence: string | null;
  reason: string;
  status: "suggested" | "no_clue";
}

export function getIdentityHint(entryId: number, mentionId: number): Promise<IdentityHint> {
  return send("POST", `/entries/${entryId}/mentions/${mentionId}/hint`, {});
}

/** With no arguments this is "confirm all". A 422 message can be shown as it is. */
export function commitEntry(entryId: number, body: Partial<CommitRequest> = {}): Promise<Entry> {
  const full: CommitRequest = { edits: [], rejected: [], mention_decisions: [], keep: [], ...body };
  return send("POST", `/entries/${entryId}/commit`, full);
}

// Facts

export function getFactHistory<T extends FactType>(type: T, id: number): Promise<FactByType[T][]> {
  return request(`/facts/${type}/${id}/history`);
}

/** Returns the new version. */
export function editFact<T extends FactType>(type: T, id: number, changes: FactEditByType[T]): Promise<FactByType[T]> {
  return send("PATCH", `/facts/${type}/${id}`, changes);
}

// Ask and corrections

/** 503 means the free daily AI quota is used up. */
export function ask(text: string, mode?: AskMode): Promise<Answer> {
  return send("POST", "/ask", { text, mode });
}

export function applyCorrection(id: number): Promise<Correction> {
  return send("POST", `/corrections/${id}/apply`);
}

export function dismissCorrection(id: number): Promise<Correction> {
  return send("POST", `/corrections/${id}/dismiss`);
}

// People

export function listPeople(): Promise<Person[]> {
  return request("/people");
}

export function getPerson(id: number): Promise<PersonDetail> {
  return request(`/people/${id}`);
}

export function editPerson(id: number, changes: PersonEdit): Promise<Person> {
  return send("PATCH", `/people/${id}`, changes);
}

/** Merges otherId into id. */
export function mergePeople(id: number, otherId: number): Promise<Person> {
  return send("POST", `/people/${id}/merge`, { other_id: otherId });
}

/** Returns the new person. */
export function splitPerson(id: number, body: SplitRequest): Promise<Person> {
  return send("POST", `/people/${id}/split`, body);
}

// Commitments

export function listCommitments(
  filters: { state?: CommitmentState; direction?: Direction } = {},
): Promise<Commitment[]> {
  return request(`/commitments${query(filters)}`);
}

export function markCommitmentDone(id: number): Promise<Commitment> {
  return send("POST", `/commitments/${id}/done`);
}

export function getDashboard(): Promise<Dashboard> {
  return request("/dashboard");
}

// Conflicts

export function listConflicts(status?: ConflictStatus): Promise<Conflict[]> {
  return request(`/conflicts${query({ status })}`);
}

export function resolveConflict(id: number, body: ResolveRequest): Promise<Conflict> {
  return send("POST", `/conflicts/${id}/resolve`, body);
}

// Calendar suggestions

export function listSuggestions(status?: SuggestionStatus): Promise<Suggestion[]> {
  return request(`/suggestions${query({ status })}`);
}

/** The only action that writes to Google Calendar. */
export function approveSuggestion(id: number): Promise<Suggestion> {
  return send("POST", `/suggestions/${id}/approve`);
}

export function dismissSuggestion(id: number): Promise<Suggestion> {
  return send("POST", `/suggestions/${id}/dismiss`);
}

// Settings

export function listAnchors(): Promise<Anchor[]> {
  return request("/anchors");
}

export function setAnchorDate(id: number, date: IsoDate | null): Promise<Anchor> {
  return send("PUT", `/anchors/${id}`, { date });
}

export function getInbox(): Promise<Inbox> {
  return request("/inbox");
}

export function exportData(): Promise<Record<string, unknown>> {
  return request("/export");
}

/** Permanent. */
export function deleteMyData(): Promise<void> {
  return request("/me/data", { method: "DELETE" });
}

// ---------- Accounts (D89) ----------

export interface UserSettings {
  reflection_email: boolean;
  reminder_email: boolean;
}

export interface Me {
  id: string;
  name: string;
  email: string | null;
  settings: UserSettings;
  /** false on servers without accounts (local development, evaluation). */
  auth_enabled: boolean;
  /** false until the server has SMTP settings: then reflections and reminders stay in the app. */
  mail_enabled: boolean;
}

export interface Session {
  token: string;
  user: Me;
}

export function getMe(): Promise<Me> {
  return request("/auth/me");
}

export async function signIn(email: string, password: string): Promise<Me> {
  const session: Session = await send("POST", "/auth/login", { email, password });
  setToken(session.token);
  return session.user;
}

export async function signUp(name: string, email: string, password: string): Promise<Me> {
  const session: Session = await send("POST", "/auth/signup", { name, email, password });
  setToken(session.token);
  return session.user;
}

export function signOut(): void {
  setToken(null);
}

export function updateSettings(settings: UserSettings): Promise<Me> {
  return send("PUT", "/auth/me/settings", settings);
}

// ---------- Weekly reflection (F7, D90) ----------

export interface ReflectionSentence {
  text: string;
  /** Fact refs ("F3"): look them up in content.facts for the entry link. */
  refs: string[];
}

export interface ReflectionFact {
  ref: string;
  type: FactType;
  id: number;
  entry_id: number;
  section: string;
  data: Record<string, string | null>;
}

export interface ReflectionContent {
  week_start: IsoDate;
  week_end: IsoDate;
  summary: string;
  sections: { key: string; title: string; sentences: ReflectionSentence[] }[];
  facts: ReflectionFact[];
  generator: "llm" | "template";
  fallback_sections: string[];
}

export interface Reflection {
  id: number;
  week_start: IsoDate;
  content: ReflectionContent;
  model: string | null;
  prompt_version: string | null;
  emailed_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export function listReflections(): Promise<Reflection[]> {
  return request("/reflections");
}

/** Any day of the week; default the last full week. Takes a few seconds (one model call). */
export function buildReflection(weekStart?: IsoDate): Promise<Reflection> {
  return send("POST", "/reflections", weekStart ? { week_start: weekStart } : {});
}

export function emailReflection(id: number): Promise<Reflection> {
  return send("POST", `/reflections/${id}/email`);
}

// ---------- Reminder notifications (F6) ----------

export interface AppNotification {
  id: number;
  kind: "due_soon" | "overdue" | "event_soon" | "birthday";
  title: string;
  due_date: IsoDate | null;
  fact_type: FactType | null;
  fact_id: number | null;
  created_at: IsoDateTime;
}

export function listNotifications(): Promise<AppNotification[]> {
  return request("/notifications");
}

export function readNotification(id: number): Promise<void> {
  return send("POST", `/notifications/${id}/read`);
}

export function readAllNotifications(): Promise<void> {
  return send("POST", "/notifications/read-all");
}
