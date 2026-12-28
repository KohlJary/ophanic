interface Row { channel: string; thisWeek: number; lastWeek: number }

export function MessageVolumeTable({ rows }: { rows: Row[] }) {
  return (
    <table className="message-volume">
      <thead><tr><th>Channel</th><th>This week</th><th>Last week</th></tr></thead>
      <tbody>{rows.map((r) => <tr key={r.channel}><td>#{r.channel}</td><td>{r.thisWeek}</td><td>{r.lastWeek}</td></tr>)}</tbody>
    </table>
  );
}
