import { useState } from 'react';
import { KindBadge } from '../../components/KindBadge';
import type { ServerMember } from '../../types';

interface TeamRosterProps {
  serverId: string;
  members: ServerMember[];
  callerRole: string;
  onKick: (memberId: string) => void;
  onRoleChange: (memberId: string, role: string) => void;
}

export function TeamRoster({ serverId, members, callerRole, onKick, onRoleChange }: TeamRosterProps) {
  const [query, setQuery] = useState('');
  const canModerate = callerRole === 'owner' || callerRole === 'admin';
  const shown = members.filter((m) => m.displayName.toLowerCase().includes(query.toLowerCase()));
  return (
    <div className="team-roster" data-server={serverId}>
      <label>
        Search
        <input value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      {shown.map((m) => (
        <div key={m.id} className="team-roster-row">
          <span>{m.displayName}</span>
          <KindBadge kind={m.kind} compact />
          {canModerate && <button onClick={() => onRoleChange(m.id, 'moderator')}>Make mod</button>}
          {canModerate && <button onClick={() => onKick(m.id)}>Kick</button>}
        </div>
      ))}
    </div>
  );
}
