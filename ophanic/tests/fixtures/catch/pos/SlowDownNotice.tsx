import { useEffect, useState } from 'react';

export function SlowDownNotice({ until }: { until: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  if (now >= until) return null;
  return (
    <div className="slow-down-notice" role="status">
      <strong>Slow down.</strong> You can send again in {Math.ceil((until - now) / 1000)}s.
    </div>
  );
}
