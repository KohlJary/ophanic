import type { ActorProfile } from '../../types';

function UserAvatar({ actor }: { actor: ActorProfile }) {
  return actor.avatarUrl
    ? <img className="avatar" src={actor.avatarUrl} alt="" />
    : <div className="avatar avatar-initials">{actor.displayName.slice(0, 1)}</div>;
}

export function ProfileSummary({ actor, joined }: { actor: ActorProfile; joined: string }) {
  return (
    <section className="profile-summary">
      <UserAvatar actor={actor} />
      <h3>{actor.displayName}</h3>
      <p>Joined {joined}</p>
    </section>
  );
}
