import { useCallback, useEffect } from 'react';
import { sendMessage } from './api';

export function useChat(channelId: string) {
  const send = useCallback(async (text: string) => {
    await sendMessage(channelId, text);
  }, [channelId]);
  useEffect(() => {
    const ws = new WebSocket('/ws');
    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (msg.type === 'message:created') refresh();
      if (msg.type === 'message:deleted') refresh();
    };
  }, []);
  function refresh() {
    return channelId;
  }
  return { send };
}
