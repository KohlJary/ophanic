const COLORS = ['#e74c3c', '#e67e22', '#f1c40f', '#2ecc71', '#3498db', '#9b59b6'];

export function RoleColorSwatch({ color, onPick }: { color: string; onPick: (c: string) => void }) {
  return (
    <div className="role-color-swatch" role="radiogroup">
      {COLORS.map((c) => (
        <button key={c} role="radio" aria-checked={c === color} style={{ background: c }} onClick={() => onPick(c)} />
      ))}
    </div>
  );
}
