interface MentionSuggestionsProps {
  users: { id: string; name: string; avatar?: string }[];
  activeIndex: number;
  onSelect: (id: string) => void;
}

export function MentionSuggestions({ users, activeIndex, onSelect }: MentionSuggestionsProps) {
  return (
    <div className="mention-suggestions" role="listbox">
      {users.map((u, i) => (
        <button key={u.id} role="option" aria-selected={i === activeIndex} onClick={() => onSelect(u.id)}>
          <span>@{u.name}</span>
        </button>
      ))}
    </div>
  );
}
