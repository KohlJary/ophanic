import React from 'react';

const API_URL = 'https://example.com/{not-a-brace}';
export const LIMIT = 3;

export function usePanel() {
  return { open: true };
}

function Helper({ x }: { x: string }) {
  return <span>{x}</span>;
}

export function Panel({ title, onClose }: { title: string; onClose: () => void }) {
  return (
    <aside className="panel">
      <header>
        <h3>Don't panic: {title}</h3>
        <button onClick={onClose}>Close</button>
      </header>
      <Helper x={API_URL} />
    </aside>
  );
}

export const SettingsPanel = (props: { userId: string }) => {
  if (!props.userId) return null;
  return <Panel title={props.userId} onClose={() => {}} />;
};
