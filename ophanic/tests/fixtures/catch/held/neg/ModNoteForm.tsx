import { useState } from 'react';

export function ModNoteForm({ memberId, onSave }: { memberId: string; onSave: (memberId: string, note: string) => void }) {
  const [note, setNote] = useState('');
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSave(memberId, note); setNote(''); }}>
      <textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Only mods see this" />
      <button type="submit" disabled={!note.trim()}>Add note</button>
    </form>
  );
}
