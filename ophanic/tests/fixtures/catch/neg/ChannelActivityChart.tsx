interface ChannelActivityChartProps {
  channelId: string;
  days: { date: string; count: number }[];
}

export function ChannelActivityChart({ channelId, days }: ChannelActivityChartProps) {
  const max = Math.max(1, ...days.map((d) => d.count));
  return (
    <svg className="channel-activity-chart" data-channel={channelId} viewBox={`0 0 ${days.length * 12} 100`}>
      {days.map((d, i) => (
        <rect key={d.date} x={i * 12} y={100 - (d.count / max) * 100} width={10} height={(d.count / max) * 100}>
          <title>{`${d.date}: ${d.count}`}</title>
        </rect>
      ))}
    </svg>
  );
}
