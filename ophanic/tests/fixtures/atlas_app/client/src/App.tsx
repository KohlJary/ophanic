import { ChatPage } from './ChatPage';
import { openView } from './registry';

export function App() {
  return (
    <div className="app">
      <nav>
        <button onClick={() => openView('settings')}>Settings</button>
      </nav>
      <ChatPage channelId="general" />
    </div>
  );
}
