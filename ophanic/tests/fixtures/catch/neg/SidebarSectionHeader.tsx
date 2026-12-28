interface SidebarSectionHeaderProps {
  title: string;
  collapsed: boolean;
  onToggle: () => void;
  onAdd?: () => void;
}

export function SidebarSectionHeader({ title, collapsed, onToggle, onAdd }: SidebarSectionHeaderProps) {
  return (
    <div className="sidebar-section-header">
      <button onClick={onToggle} aria-expanded={!collapsed}>{collapsed ? '▸' : '▾'}</button>
      <h4>{title}</h4>
      {onAdd && <button onClick={onAdd} aria-label={`Add to ${title}`}>+</button>}
    </div>
  );
}
