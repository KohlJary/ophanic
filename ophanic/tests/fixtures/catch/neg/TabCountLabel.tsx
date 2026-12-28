export function TabCountLabel({ label, count }: { label: string; count: number }) {
  return (
    <span className="tab-count-label">
      {label}
      {count > 0 && <em className="pill">{count > 99 ? '99+' : count}</em>}
    </span>
  );
}
