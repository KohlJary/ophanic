import { AuthorKindBadge } from '../../components/KindBadge';
import type { PinnedMessage } from '../../types';

interface PinsListProps {
  pinned: PinnedMessage[];
  channelName: string;
  onJump: (id: string) => void;
  onUnpin: (id: string) => void;
}

export function PinsList({ pinned, channelName, onJump, onUnpin }: PinsListProps) {
  return (
    <div className="pins-list">
      <strong>Pinned in #{channelName}</strong>
      {pinned.map((p) => (
        <div key={p.id}>
          <AuthorKindBadge author={p.author} message={p} compact />
          <span onClick={() => onJump(p.id)}>{p.excerpt}</span>
          <button onClick={() => onUnpin(p.id)}>Unpin</button>
        </div>
      ))}
    </div>
  );
}
