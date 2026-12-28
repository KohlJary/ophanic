const BASE = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { credentials: 'include', ...options });
  return res.json();
}

export function sendMessage(channelId: string, text: string) {
  return request(`/channels/${channelId}/messages`, { method: 'POST', body: JSON.stringify({ text }) });
}

export function listMessages(channelId: string) {
  return request(`/channels/${channelId}/messages`);
}

export function deleteMessage(id: string) {
  return request(`/admin/messages/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function neverUsedWrapper() {
  return request('/admin/stats');
}

export function loadAnything(url: string) {
  return fetch(url);
}
