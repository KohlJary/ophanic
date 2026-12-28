const COMMON = ['👍', '❤️', '😂', '🎉', '😮', '😢'];

interface ReactionPickerProps {
  onSelect: (emoji: string) => void;
  onClose: () => void;
  anchorRect: DOMRect;
}

export function ReactionPicker({ onSelect, onClose, anchorRect }: ReactionPickerProps) {
  return (
    <div className="reaction-picker" style={{ top: anchorRect.top - 40, left: anchorRect.left }}>
      {COMMON.map((e) => (
        <button key={e} onClick={() => { onSelect(e); onClose(); }}>{e}</button>
      ))}
    </div>
  );
}
