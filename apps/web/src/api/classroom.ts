export async function classroomApi<T>(path: string, body?: object): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/account/')) {
      window.dispatchEvent(new Event('session-ended'));
    }
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.message || '请求失败，请重试。');
  }
  return response.json();
}

export async function hubRequest<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
    body?: object | FormData;
  } = {},
): Promise<T> {
  const method = options.method ?? (options.body !== undefined ? 'POST' : 'GET');
  const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;

  if (options.body !== undefined) {
    if (isForm) {
      payload = options.body as FormData;
    } else {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(options.body);
    }
  }

  const response = await fetch('/api/v1' + path, {
    method,
    headers,
    body: payload,
    cache: 'no-store',
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/account/')) {
      window.dispatchEvent(new Event('session-ended'));
    }
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.message || '请求失败，请重试。');
  }
  return response.json();
}

/** Teacher staging tray in localStorage for adding legal sources / live cases into Task Packages or AI PPTs */
export interface StagedTeachingMaterial {
  id: string;
  kind: 'legal_source' | 'case_read' | 'crime_read' | 'moot_court';
  title: string;
  subtitle: string;
  external_url?: string;
  target_route?: string;
  summary?: string;
}

const TRAY_KEY = 'nwupl_teacher_staging_tray_v1';

export function getStagedMaterials(): StagedTeachingMaterial[] {
  try {
    const raw = localStorage.getItem(TRAY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function addStagedMaterial(item: StagedTeachingMaterial): StagedTeachingMaterial[] {
  const list = getStagedMaterials().filter((x) => x.id !== item.id);
  const next = [item, ...list].slice(0, 30);
  try {
    localStorage.setItem(TRAY_KEY, JSON.stringify(next));
    window.dispatchEvent(new Event('staging-tray-updated'));
  } catch {
    // ignore storage quota errors
  }
  return next;
}

export function removeStagedMaterial(id: string): StagedTeachingMaterial[] {
  const next = getStagedMaterials().filter((x) => x.id !== id);
  try {
    localStorage.setItem(TRAY_KEY, JSON.stringify(next));
    window.dispatchEvent(new Event('staging-tray-updated'));
  } catch {
    // ignore
  }
  return next;
}

export function clearStagedMaterials(): void {
  try {
    localStorage.removeItem(TRAY_KEY);
    window.dispatchEvent(new Event('staging-tray-updated'));
  } catch {
    // ignore
  }
}
