export function ChannelPurgeButton({ channelId, onPurge }: { channelId: string; onPurge: (id: string) => void }) {
  return <button className="danger" onClick={() => confirm('Delete every message?') && onPurge(channelId)}>Purge channel</button>;
}
