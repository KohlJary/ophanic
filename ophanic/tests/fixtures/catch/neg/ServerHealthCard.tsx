interface ServerHealthCardProps {
  serverId: string;
  activeThisWeek: number;
  messagesToday: number;
  trend: number;
}

export function ServerHealthCard({ serverId, activeThisWeek, messagesToday, trend }: ServerHealthCardProps) {
  return (
    <div className="server-health-card" data-server={serverId}>
      <h3>Server health</h3>
      <span>{activeThisWeek} active this week</span>
      <span>{messagesToday} messages today</span>
      <span className={trend >= 0 ? 'up' : 'down'}>{trend >= 0 ? '▲' : '▼'} {Math.abs(trend)}%</span>
    </div>
  );
}
