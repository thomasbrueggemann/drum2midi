export function clock(s: number, digits = 1): string {
  const scale = 10 ** digits;
  const total = Math.round(Math.max(s, 0) * scale) / scale;
  const m = Math.floor(total / 60);
  return `${m}:${(total - m * 60).toFixed(digits).padStart(digits ? 3 + digits : 2, "0")}`;
}
export function parseClock(text: string): number | null {
  const parts = text.trim().split(":").map(Number);
  if (!text.trim() || parts.length > 3 || parts.some((p) => !Number.isFinite(p) || p < 0)) return null;
  return parts.reduce((sum, p) => sum * 60 + p, 0);
}
export const signed = (n: number, digits = 1) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(digits)}`;
export const safeName = (s: string) => s.replace(/[/\\:*?"<>|]/g, "-");
