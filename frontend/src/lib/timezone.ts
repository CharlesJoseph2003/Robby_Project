export const DISPLAY_TZ = "America/New_York";

function partsInZone(date: Date, timeZone: string) {
  const dtf = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
  const map: Record<string, string> = {};
  for (const part of dtf.formatToParts(date)) {
    if (part.type !== "literal") map[part.type] = part.value;
  }
  return {
    year: Number(map.year),
    month: Number(map.month),
    day: Number(map.day),
    hour: Number(map.hour) % 24,
    minute: Number(map.minute),
    second: Number(map.second),
  };
}

/**
 * A UTC ISO8601 timestamp -> the "YYYY-MM-DDTHH:mm" value a
 * <input type="datetime-local"> needs to display that same moment as
 * wall-clock time in `timeZone`.
 */
export function utcIsoToZonedInputValue(iso: string, timeZone: string = DISPLAY_TZ): string {
  const date = new Date(iso);
  const p = partsInZone(date, timeZone);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`;
}

/**
 * The value of an <input type="datetime-local"> (a wall-clock time with
 * no zone of its own) -> the UTC ISO8601 "...Z" instant that wall-clock
 * time represents when read as `timeZone`.
 */
export function zonedInputValueToUtcIso(value: string, timeZone: string = DISPLAY_TZ): string {
  const [datePart, timePart] = value.split("T");
  const [year, month, day] = datePart.split("-").map(Number);
  const [hour, minute] = (timePart ?? "00:00").split(":").map(Number);

  // Guess the instant by treating the entered wall-clock numbers as UTC,
  // see how that guess reads back in `timeZone`, and correct by the
  // difference -- the standard Intl-only zoned-to-UTC conversion.
  const guessUtcMillis = Date.UTC(year, month - 1, day, hour, minute, 0);
  const p = partsInZone(new Date(guessUtcMillis), timeZone);
  const asIfUtcMillis = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  const offsetMillis = asIfUtcMillis - guessUtcMillis;
  const correctedMillis = guessUtcMillis - offsetMillis;

  return new Date(correctedMillis).toISOString().replace(/\.\d{3}Z$/, "Z");
}
