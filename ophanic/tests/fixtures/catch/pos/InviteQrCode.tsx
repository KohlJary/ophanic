import { useMemo, useState } from 'react';
import { qrDataUrl } from '../../lib/qr';

export function InviteQrCode({ url }: { url: string }) {
  const [big, setBig] = useState(false);
  const src = useMemo(() => qrDataUrl(url), [url]);
  return (
    <span className="invite-qr-code">
      <img src={src} alt="Scan to join" width={big ? 320 : 120} />
      <button onClick={() => setBig(!big)}>{big ? 'Smaller' : 'Bigger'}</button>
    </span>
  );
}
