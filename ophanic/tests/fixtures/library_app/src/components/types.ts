export interface Message { id: string; text: string }

export interface MessageItemProps {
  message: Message;
  onReply?: () => void;
  compact?: boolean;
}
