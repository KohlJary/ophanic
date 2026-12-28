import React from 'react';
import Avatar from './Avatar';
import { Button } from './Button';

type ChatBubbleProps = { message: { id: string; text: string }; onReply?: () => void };

export function ChatBubble({ message, onReply }: ChatBubbleProps) {
  return (
    <div className="bubble">
      <Avatar src={message.id} />
      <p>{message.text}</p>
      <Button label="Reply" onPress={() => onReply?.()} />
    </div>
  );
}
