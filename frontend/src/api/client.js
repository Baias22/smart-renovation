const API_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

async function request(path, options = {}) {
  const token = localStorage.getItem('sr_token');
  const response = await fetch(`${API_URL}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(options.headers || {}) },
    ...options,
  });
  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json') ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof payload === 'object' ? (payload.error?.message || payload.detail || payload.message || 'Ошибка сервера') : payload;
    throw new Error(Array.isArray(message) ? message.map((x) => x.msg || JSON.stringify(x)).join('; ') : String(message));
  }
  return payload;
}

export const api = {
  register: (email, password) => request('/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  login: (email, password) => request('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  me: () => request('/auth/me'),
  logout: () => request('/auth/logout', { method: 'POST', body: JSON.stringify({}) }),
  currentProject: () => request('/projects/current'),
  saveProject: (data) => request('/projects/current', { method: 'PUT', body: JSON.stringify({ title: 'Мой ремонт', data }) }),
  health: () => request('/health'),
  rooms: () => request('/rooms'),
  surfaces: () => request('/surfaces'),
  materials: (surface) => request(`/materials${surface ? `?surface=${encodeURIComponent(surface)}` : ''}`),
  recommendations: (materialId) => request(`/materials/recommendations?material_id=${materialId}`),
  estimate: (body) => request('/estimate', { method: 'POST', body: JSON.stringify(body) }),
  exportPdf: async (data) => {
    const token = localStorage.getItem('sr_token');
    const response = await fetch(`${API_URL}/export/pdf`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(data) });
    if (!response.ok) { let message = 'Не удалось сформировать PDF.'; try { const payload = await response.json(); message = payload.error?.message || payload.detail || message; } catch {} throw new Error(message); }
    return response.blob();
  },
  checkEstimate: async (file, roomType, area) => {
    const form = new FormData(); form.append('file', file);
    if (roomType) form.append('room_type', roomType);
    if (area) form.append('area_m2', String(area));
    const response = await fetch(`${API_URL}/check-estimate`, { method: 'POST', body: form });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error?.message || payload.detail || 'Не удалось проверить файл');
    return payload;
  },
};


export async function applyTexture(file, regions, protectedPolygons = []) {
  const form = new FormData();
  form.append('file', file, file.name || 'room-stage.jpg');
  form.append('regions', JSON.stringify(regions));
  form.append('protected', JSON.stringify(protectedPolygons));
  const response = await fetch(`${API_URL}/visualize/apply-texture`, { method: 'POST', body: form });
  if (!response.ok) {
    let message = 'Не удалось обработать фотографию.';
    try { const data = await response.json(); message = data.error?.message || data.detail || message; } catch {}
    throw new Error(message);
  }
  return URL.createObjectURL(await response.blob());
}

export async function detectRoomSurfaces(file) {
  const form = new FormData();
  form.append('file', file);
  const response = await fetch(`${API_URL}/visualize/detect-surfaces`, { method: 'POST', body: form });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error?.message || payload.detail || 'Не удалось распознать поверхности.');
  return payload;
}


export async function generateRealisticImage(file, regions, protectedPolygons = [], prompt = '') {
  const form = new FormData();
  form.append('file', file, file.name || 'room-stage.jpg');
  form.append('regions', JSON.stringify(regions));
  form.append('protected', JSON.stringify(protectedPolygons));
  form.append('prompt', prompt);
  form.append('steps', '34');
  form.append('strength', '0.68');
  const response = await fetch(`${API_URL}/visualize/generate-realistic`, { method: 'POST', body: form });
  if (!response.ok) {
    let message = 'AI не смог обработать фотографию.';
    try { const data = await response.json(); message = data.error?.message || data.detail || message; } catch {}
    throw new Error(message);
  }
  const blob = await response.blob();
  return { url: URL.createObjectURL(blob), qualityGuard: response.headers.get('X-SR-Quality-Guard'), reviewRequired: response.headers.get('X-SR-Review-Required') === 'true', materialDetail: response.headers.get('X-SR-Material-Detail') || 'unknown' };
}

export async function getRealisticAiStatus() {
  const response = await fetch(`${API_URL}/visualize/ai-status`);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error?.message || 'Не удалось проверить AI-модуль.');
  return payload;
}


export async function segmentWithSam2(file, points, labels = []) {
  const form = new FormData();
  form.append('file', file, file.name || 'room.jpg');
  form.append('points', JSON.stringify(points));
  form.append('labels', JSON.stringify(labels.length ? labels : points.map(() => 1)));
  const response = await fetch(`${API_URL}/visualize/sam2-segment`, { method: 'POST', body: form });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error?.message || payload.detail || 'SAM 2 не смогла выделить область.');
  return payload;
}

export async function getCatalogQualityAnalytics() {
  return request('/analytics/catalog-quality');
}
