import { useState } from 'react';

interface Props {
  voice: { bitrate: number; noiseSuppression: boolean };
  onSave: (v: { bitrate: number; noiseSuppression: boolean }) => void;
}

export function VoiceQualitySettings({ voice, onSave }: Props) {
  const [bitrate, setBitrate] = useState(voice.bitrate);
  const [ns, setNs] = useState(voice.noiseSuppression);
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSave({ bitrate, noiseSuppression: ns }); }}>
      <label>Bitrate
        <select value={bitrate} onChange={(e) => setBitrate(Number(e.target.value))}>
          <option value={32}>32 kbps</option><option value={64}>64 kbps</option><option value={128}>128 kbps</option>
        </select>
      </label>
      <label><input type="checkbox" checked={ns} onChange={(e) => setNs(e.target.checked)} /> Noise suppression</label>
      <button type="submit">Save</button>
    </form>
  );
}
