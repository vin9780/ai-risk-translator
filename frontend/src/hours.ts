/** Opening hours of the deployed app (the AWS schedule starts and stops it). Shown on the welcome screen and
 *  when the API is closed. Times are Toronto time; the visitor's own time zone is shown alongside. */
export const HOURS_LABEL = "Monday–Friday, 9:00 am – 6:00 pm Toronto time";

const TZ = "America/Toronto";

/** Is it inside opening hours right now (Toronto time)? */
export function isOpenNow(now = new Date()): boolean {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, weekday: "short", hour: "numeric", hour12: false })
    .formatToParts(now);
  const day = parts.find((p) => p.type === "weekday")?.value ?? "";
  const hour = Number(parts.find((p) => p.type === "hour")?.value ?? 0);
  return !["Sat", "Sun"].includes(day) && hour >= 9 && hour < 18;
}

export const CLOSED_MESSAGE =
  `The dashboard is closed right now. It runs ${HOURS_LABEL}, so please come back then.`;
