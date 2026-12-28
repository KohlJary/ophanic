interface KickConfirmDialogProps {
  memberName: string;
  onConfirm: () => void;
  onCancel: () => void;
}

export function KickConfirmDialog({ memberName, onConfirm, onCancel }: KickConfirmDialogProps) {
  return (
    <div className="dialog-backdrop" role="dialog" aria-modal>
      <div className="dialog">
        <h2>Kick {memberName}?</h2>
        <p>They can rejoin with a new invite.</p>
        <button onClick={onCancel}>Cancel</button>
        <button className="danger" onClick={onConfirm}>Kick</button>
      </div>
    </div>
  );
}
