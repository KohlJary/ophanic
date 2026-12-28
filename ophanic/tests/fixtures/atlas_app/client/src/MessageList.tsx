import * as api from './api';

export function MessageList({ channelId }: { channelId: string }) {
  return (
    <ul>
      <li>
        <button onClick={() => api.deleteMessage(channelId)}>Delete</button>
        <button onClick={() => api.loadAnything(window.location.href)}>Reload</button>
      </li>
    </ul>
  );
}
