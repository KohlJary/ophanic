interface ExportProgressProps {
  progress: number;
  downloadUrl?: string;
  onCancel: () => void;
}

export function ExportProgress({ progress, downloadUrl, onCancel }: ExportProgressProps) {
  if (downloadUrl) return <a className="export-download" href={downloadUrl} download>Download</a>;
  return (
    <div className="export-progress">
      <progress value={progress} max={100} />
      <span>{progress}%</span>
      <button onClick={onCancel}>Cancel</button>
    </div>
  );
}
