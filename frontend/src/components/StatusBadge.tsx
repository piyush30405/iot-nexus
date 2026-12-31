export type Tone = "ok" | "warn" | "error" | "neutral";

const ICON: Record<Tone, string> = { ok: "✓", warn: "!", error: "✕", neutral: "•" };

/** Status is always conveyed by text and an icon, never by colour alone (PRP UX requirements). */
export function StatusBadge({ tone, label }: { tone: Tone; label: string }) {
  return (
    <span className={`badge badge-${tone}`}>
      <span aria-hidden="true">{ICON[tone]}</span> {label}
    </span>
  );
}
