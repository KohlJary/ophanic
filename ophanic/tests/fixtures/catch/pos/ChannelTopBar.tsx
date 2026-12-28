interface ChannelTopBarProps {
  channelName: string;
  channelTopic?: string;
  connected: boolean;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export function ChannelTopBar({ channelName, channelTopic, connected, onOpenSettings, onLogout }: ChannelTopBarProps) {
  return (
    <header className="channel-top-bar">
      <div>
        <span>#{channelName}</span>
        {channelTopic && <span className="topic">{channelTopic}</span>}
      </div>
      <span className={connected ? 'dot-on' : 'dot-off'} />
      <button onClick={onOpenSettings}>Settings</button>
      <button onClick={onLogout}>Log out</button>
    </header>
  );
}
