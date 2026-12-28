export function MemberKindTag({ kind, compact }: { kind: 'daemon' | 'helper' | 'person'; compact?: boolean }) {
  if (kind === 'person') return null;
  return <span className={`member-kind-tag ${compact ? 'compact' : ''}`}>{kind}</span>;
}
