import { useChat } from './useChat';
import { Composer } from './Composer';
import { MessageList } from './MessageList';

export function ChatPage({ channelId }: { channelId: string }) {
  const { send } = useChat(channelId);
  return (
    <section>
      <MessageList channelId={channelId} />
      <Composer onSend={send} />
    </section>
  );
}
