const views = new Map();

export function registerView(def) {
  views.set(def.id, def);
}

export function openView(id: string) {
  return views.get(id);
}
