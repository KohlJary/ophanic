import { useState } from 'react';

export function Composer({ onSend }: { onSend: (text: string) => void }) {
  const [text, setText] = useState('');
  const submit = () => {
    onSend(text);
    setText('');
  };
  return (
    <form>
      <input value={text} onChange={(e) => setText(e.target.value)} />
      <button className="send-btn" onClick={submit}>Send</button>
    </form>
  );
}
