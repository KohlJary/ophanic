import { useState } from 'react';

function CopyCommand({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="copy-command">
      <code>{text}</code>
      <button onClick={() => { navigator.clipboard.writeText(text); setCopied(true); }}>{copied ? 'Copied' : 'Copy'}</button>
    </div>
  );
}

export function SetupSteps({ token }: { token: string }) {
  return (
    <ol className="setup-steps">
      <li>Install the CLI <CopyCommand text="npm i -g babelr-cli" /></li>
      <li>Log in <CopyCommand text={`babelr login ${token}`} /></li>
    </ol>
  );
}
