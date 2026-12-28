import * as api from './api';

export function SettingsView() {
  return (
    <div>
      <button className="danger" onClick={() => api.deleteMessage('all')}>Clear</button>
    </div>
  );
}
