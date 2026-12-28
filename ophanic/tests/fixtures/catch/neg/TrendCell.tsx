export function TrendCell({ value, previous }: { value: number; previous: number }) {
  const delta = previous === 0 ? 0 : Math.round(((value - previous) / previous) * 100);
  return (
    <td className="trend-cell">
      {value}
      <small className={delta >= 0 ? 'up' : 'down'}>{delta >= 0 ? '+' : ''}{delta}%</small>
    </td>
  );
}
