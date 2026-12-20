export type DemoIdentity = { id: string; display_name: string; role: 'student' | 'teacher' | 'project_owner' };
export type Identity = DemoIdentity & { auth_version: number; permissions: string[] };
export type ContentSummary = { ref: { id: string; version: number }; kind: string; title: string; status: string };
export type PublicCase = { ref: { id: string; version: number }; title: string; background: string;
  materials: { id: string; title: string; text: string }[]; review: { status: string } };

export async function accessJson<T>(path: string, _user?: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000),
    cache: 'no-store',
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.message || '暂时无法读取资料。');
  }
  return response.json();
}
