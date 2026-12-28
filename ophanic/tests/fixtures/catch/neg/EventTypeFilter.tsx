const TYPES = ['joined', 'left', 'channel_created', 'role_changed', 'pinned', 'invite_created'] as const;
type EventType = typeof TYPES[number];

interface EventTypeFilterProps {
  selected: EventType[];
  onChange: (next: EventType[]) => void;
}

export function EventTypeFilter({ selected, onChange }: EventTypeFilterProps) {
  return (
    <fieldset className="event-type-filter">
      <legend>Show</legend>
      {TYPES.map((t) => (
        <label key={t}>
          <input type="checkbox" checked={selected.includes(t)}
            onChange={(e) => onChange(e.target.checked ? [...selected, t] : selected.filter((x) => x !== t))} />
          {t.replace('_', ' ')}
        </label>
      ))}
    </fieldset>
  );
}
