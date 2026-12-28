import { useState, ReactNode } from 'react';

interface Tab { id: string; label: string }
interface TabSwitcherProps {
  tabs: Tab[];
  activeTab?: string;
  onTabChange?: (id: string) => void;
  renderContent: (id: string) => ReactNode;
  title?: string;
}

export function TabSwitcher({ tabs, activeTab, onTabChange, renderContent, title }: TabSwitcherProps) {
  const [current, setCurrent] = useState(activeTab ?? tabs[0]?.id);
  return (
    <div className="tab-switcher">
      {title && <header><h2>{title}</h2></header>}
      <nav>
        {tabs.map((t) => (
          <button key={t.id} className={t.id === current ? 'active' : ''}
            onClick={() => { setCurrent(t.id); onTabChange?.(t.id); }}>{t.label}</button>
        ))}
      </nav>
      <div>{current && renderContent(current)}</div>
    </div>
  );
}
