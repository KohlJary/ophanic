interface ProfileStatsRowProps {
  userId: string;
  stats: { label: string; value: number }[];
}

export function ProfileStatsRow({ userId, stats }: ProfileStatsRowProps) {
  return (
    <dl className="profile-stats-row" data-user={userId}>
      {stats.map((s) => (
        <div key={s.label}><dt>{s.label}</dt><dd>{s.value}</dd></div>
      ))}
    </dl>
  );
}
