// Dates and durations, always through Intl so they follow the reader's locale.

const day = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "long",
  year: "numeric",
});
const clock = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
});

export function parse(value: string): Date | null {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function dayName(date: Date): string {
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return day.format(date);
}

export const formatDay = (date: Date) => day.format(date);
export const formatTime = (date: Date) => clock.format(date);

/** "today at 7:16 PM", "yesterday at 9:02 AM", "on 8 December 2026 at 7:16 PM" */
export function moment(value: string): string {
  const date = parse(value);
  if (!date) return value;
  const name = dayName(date);
  const prefix =
    name === "Today" || name === "Yesterday"
      ? name.toLowerCase()
      : "on " + name;
  return `${prefix} at ${clock.format(date)}`;
}

/** 75 -> "1:15", 3723 -> "1:02:03" */
export function elapsed(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = String(safe % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}
