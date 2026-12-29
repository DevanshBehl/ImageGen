import type { Conversation, Image, Job } from "./api";

const DAY = 86_400_000;

export function groupByDate(items: Conversation[]): [string, Conversation[]][] {
  const today = new Date().setHours(0, 0, 0, 0);
  const groups: [string, Conversation[]][] = [
    ["Today", []], ["Yesterday", []], ["Previous 7 days", []], ["Older", []]];
  for (const item of items) {
    const at = item.updated_at;
    const index = at >= today ? 0 : at >= today - DAY ? 1 : at >= today - 7 * DAY ? 2 : 3;
    groups[index]![1].push(item);
  }
  return groups.filter(([, list]) => list.length);
}

export function duration(seconds: number): string {
  if (seconds < 60) return "less than a minute";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function bytes(n: number): string {
  if (n === 0) return "None";
  if (n < 1e6) return `${Math.max(1, Math.round(n / 1e3))} KB`;
  return n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`;
}

export const dateTime = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/** Stable names: "Original" for uploads, "Version n" for results, in order of creation. */
export function imageNames(images: Image[]): Map<string, string> {
  const originals = images.filter((i) => i.kind === "original");
  const names = new Map<string, string>();
  originals.forEach((image, i) =>
    names.set(image.id, originals.length > 1 ? `Original ${i + 1}` : "Original"));
  images.filter((i) => i.kind === "generated").forEach((image, i) =>
    names.set(image.id, `Version ${i + 1}`));
  images.filter((i) => i.kind === "reference").forEach((image, i) =>
    names.set(image.id, `Reference ${i + 1}`));
  return names;
}

export const timeLeft = (seconds: number) =>
  seconds < 60 ? "Less than a minute left" : `About ${duration(seconds)} left`;

/** Seconds left for a running edit: from its own pace once known, else from past edits. */
export function secondsLeft(job: Job, now: number, estimate: number): number {
  const elapsed = Math.max(0, (now - (job.started_at ?? now)) / 1000);
  if (job.step && job.total_steps && job.step >= 3)
    return (elapsed / job.step) * (job.total_steps - job.step);
  return Math.max(0, estimate - elapsed);
}
