import { useEffect, useState } from 'react';
import { fetchProfile } from '../../api';

interface Props {
  userId: string;
  anchorRect: DOMRect;
  onClose: () => void;
  onMessage: (userId: string) => void;
}

export function UserPopover({ userId, anchorRect, onClose, onMessage }: Props) {
  const [profile, setProfile] = useState<{ name: string; avatar: string } | null>(null);
  useEffect(() => { fetchProfile(userId).then(setProfile); }, [userId]);
  if (!profile) return null;
  return (
    <div className="user-popover" style={{ top: anchorRect.bottom, left: anchorRect.left }}>
      <img src={profile.avatar} alt="" />
      <span>{profile.name}</span>
      <button onClick={() => onMessage(userId)}>Message</button>
      <button onClick={onClose}>Close</button>
    </div>
  );
}
