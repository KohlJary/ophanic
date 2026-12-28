import { useState } from 'react';

export function NewChannelDialog({ onCreateChannel, onClose }: { onCreateChannel: (name: string, kind: string) => void; onClose: () => void }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState('text');
  return (
    <div className="dialog">
      <h2>New channel</h2>
      <form onSubmit={(e) => { e.preventDefault(); onCreateChannel(name, kind); onClose(); }}>
        <label>Name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label><input type="radio" checked={kind === 'text'} onChange={() => setKind('text')} /> Text</label>
        <label><input type="radio" checked={kind === 'voice'} onChange={() => setKind('voice')} /> Voice</label>
        <button type="submit">Create</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </form>
    </div>
  );
}
