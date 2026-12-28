import { useState, ReactNode } from 'react';

interface SearchableListProps<T> {
  items: T[];
  getId: (item: T) => string;
  getSearchText: (item: T) => string;
  renderItem: (item: T) => ReactNode;
  title: string;
  onClose?: () => void;
  placeholder?: string;
}

export function SearchableList<T>({ items, getId, getSearchText, renderItem, title, onClose, placeholder }: SearchableListProps<T>) {
  const [q, setQ] = useState('');
  const shown = items.filter((i) => getSearchText(i).toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="searchable-list">
      <header>
        <h2>{title}</h2>
        {onClose && <button onClick={onClose}>×</button>}
      </header>
      <input placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)} />
      <div>{shown.map((i) => <div key={getId(i)}>{renderItem(i)}</div>)}</div>
    </div>
  );
}
