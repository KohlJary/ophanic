export function WhoIsTyping({ users }: { users: string[] }) {
  if (users.length === 0) return null;
  const text = users.length === 1 ? `${users[0]} is typing…` : `${users.length} people are typing…`;
  return (
    <div className="who-is-typing">
      <span>{text}</span>
    </div>
  );
}
