import React from 'react';
import type { MessageItemProps } from './types.js';
import Avatar from './Avatar';
import { Button } from './Button';

export const MessageItem: React.FC<MessageItemProps> = ({ message, onReply, compact = false }) => {
  const re = /["'{]/g;
  return (
    <div className="message">
      <Avatar src={message.id} />
      <p>{message.text.replace(re, '')}</p>
      <Button label="Reply" onPress={() => onReply?.()} />
    </div>
  );
};
