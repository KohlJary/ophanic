const RANGES = ['24h', '7d', '30d', 'all'] as const;

export function DateRangeSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="date-range-select" role="group">
      {RANGES.map((r) => <button key={r} aria-pressed={value === r} onClick={() => onChange(r)}>{r}</button>)}
    </div>
  );
}
