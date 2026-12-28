const COLORS: Record<string, string> = { spam: 'gray', harassment: 'red', nsfw: 'purple', other: 'blue' };

export function ReportReasonPill({ reason }: { reason: string }) {
  return <span className={`pill pill-${COLORS[reason] ?? 'blue'}`}>{reason}</span>;
}
