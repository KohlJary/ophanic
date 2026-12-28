export function MemberCountBadge({ count, online }: { count: number; online: number }) {
  return (
    <span className="member-count-badge" title={`${online} online`}>
      {count.toLocaleString()} members
    </span>
  );
}
