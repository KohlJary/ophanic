import { useEffect, useRef } from 'react';
import type { ActorProfile } from '../../types';

interface CallParticipantProps {
  actor: ActorProfile;
  stream: MediaStream | null;
  speaking: boolean;
  muted?: boolean;
  isSelf?: boolean;
}

export function CallParticipant({ actor, stream, speaking, muted, isSelf }: CallParticipantProps) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => { if (ref.current) ref.current.srcObject = stream; }, [stream]);
  return (
    <div className={`call-participant ${speaking ? 'speaking' : ''}`}>
      {stream ? <video ref={ref} autoPlay muted={isSelf} /> : <img src={actor.avatarUrl} alt="" />}
      <span>{actor.displayName}{muted ? ' (muted)' : ''}</span>
    </div>
  );
}
