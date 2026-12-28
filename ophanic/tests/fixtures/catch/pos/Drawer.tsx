import type { ReactNode } from 'react';

interface DrawerProps {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}

export function Drawer({ title, onClose, children, wide }: DrawerProps) {
  return (
    <aside className={`drawer ${wide ? 'drawer-wide' : ''}`}>
      <header>
        <h3>{title}</h3>
        <button onClick={onClose} aria-label="Close">×</button>
      </header>
      <div className="drawer-body">{children}</div>
    </aside>
  );
}
