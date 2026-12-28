const OPTIONS = [
  { value: 1800, label: '30 minutes' },
  { value: 86400, label: '1 day' },
  { value: 604800, label: '7 days' },
  { value: 0, label: 'Never' },
];

export function InviteExpiryPicker({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <label className="invite-expiry">
      Expires after
      <select value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </label>
  );
}
