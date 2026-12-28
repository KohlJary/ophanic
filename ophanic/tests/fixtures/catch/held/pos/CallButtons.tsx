interface CallButtonsProps {
  voice: { muted: boolean; deafened: boolean };
  onLeave: () => void;
  onToggleMute: () => void;
  onToggleDeafen: () => void;
}

export function CallButtons({ voice, onLeave, onToggleMute, onToggleDeafen }: CallButtonsProps) {
  return (
    <div className="call-buttons">
      <button onClick={onToggleMute}>{voice.muted ? 'Unmute' : 'Mute'}</button>
      <button onClick={onToggleDeafen}>{voice.deafened ? 'Undeafen' : 'Deafen'}</button>
      <button className="danger" onClick={onLeave}>Leave</button>
    </div>
  );
}
