import type { ServerEvent } from '../../types';

function DayHeading({ date }: { date: string }) {
  return <h4 className="day-heading">{date}</h4>;
}

export function ActivityFeed({ groups }: { groups: { date: string; events: ServerEvent[] }[] }) {
  return (
    <section className="activity-feed">
      {groups.map((g) => (
        <div key={g.date}>
          <DayHeading date={g.date} />
          <ul>{g.events.map((e) => <li key={e.id}>{e.summary}</li>)}</ul>
        </div>
      ))}
    </section>
  );
}
