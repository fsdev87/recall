// Display helpers. Dates from the API are plain YYYY-MM-DD strings: never pass them to new Date()
// directly, because that reads them as UTC midnight and can show the previous day.

import type { IsoDate, IsoDateTime, IsoTime, PersonRef } from "./api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function parts(date: IsoDate): [number, number, number] {
  const [y, m, d] = date.slice(0, 10).split("-").map(Number);
  return [y, m, d];
}

/** "Fri 27 Nov 2026" */
export function formatDate(date: IsoDate | null | undefined): string {
  if (!date) return "";
  const [y, m, d] = parts(date);
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return `${WEEKDAYS[weekday]} ${d} ${MONTHS[m - 1]} ${y}`;
}

/** "2 Dec" plus the year when given. */
export function formatMonthDay(month: number | null, day: number | null, year?: number | null): string {
  if (!month || !day) return "date unclear";
  return `${day} ${MONTHS[month - 1]}${year ? ` ${year}` : ""}`;
}

/** "11:00" from "11:00:00". */
export function formatTime(time: IsoTime | null | undefined): string {
  return time ? time.slice(0, 5) : "";
}

/** An instant in the viewer's timezone: "22 Nov 2026, 21:45". */
export function formatDateTime(value: IsoDateTime | null | undefined): string {
  if (!value) return "";
  return new Date(value).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Today in the viewer's timezone as YYYY-MM-DD. */
export function todayIso(): IsoDate {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** Whole days from today to the date (negative = past). */
export function daysFromToday(date: IsoDate): number {
  const [y, m, d] = parts(date);
  const [ty, tm, td] = parts(todayIso());
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(ty, tm - 1, td)) / 86_400_000);
}

/** "Hamza (cousin)" */
export function personName(person: Pick<PersonRef, "display_name" | "disambiguator"> | null | undefined): string {
  if (!person) return "Unknown person";
  return person.disambiguator ? `${person.display_name} (${person.disambiguator})` : person.display_name;
}

/** "event_poster" -> "Event poster" */
export function humanise(value: string | null | undefined): string {
  if (!value) return "";
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function plural(count: number, word: string, many = `${word}s`): string {
  return `${count} ${count === 1 ? word : many}`;
}
