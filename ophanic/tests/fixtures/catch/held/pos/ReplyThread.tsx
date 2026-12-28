import { MessageItem } from '../../components/MessageItem';
import { MessageInput } from '../../components/MessageInput';

interface ReplyThreadProps {
  parentMessage: any;
  replies: any[];
  onSendReply: (text: string) => void;
  onClose: () => void;
}

export function ReplyThread({ parentMessage, replies, onSendReply, onClose }: ReplyThreadProps) {
  return (
    <div className="reply-thread">
      <button onClick={onClose}>Close</button>
      <MessageItem data={parentMessage} compact={false} />
      {replies.map((r) => <MessageItem key={r.id} data={r} compact />)}
      <MessageInput onSend={onSendReply} disabled={false} />
    </div>
  );
}
