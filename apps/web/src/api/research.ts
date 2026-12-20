export type Ref = { id: string; version: number };
export type Entry = { ref: Ref; title: string; category: string; filename: string; provenance: string | null;
  review: { status: string; reviewer_id?: string; reviewed_at?: string }; verification: string; note: string;
  effective_on?: string; effective_until?: string; jurisdiction?: string; published_on?: string; verified_on?: string };
export type Span = { id: string; source: Ref; locator: string; text: string; urls?: string[]; page?: number };
export type Hit = { span: Span; source: Entry; applicability_note: string; method: string; scores: Record<string,number> };
export type Finding = { existence: string; support: string; message: string; context: Span[] };
export type UploadResult = { upload_id: string; status: string; message: string };

async function call(_user: string, path: string, options: RequestInit = {}) {
  const response = await fetch('/api/v1' + path, { ...options, cache: 'no-store',
    headers: { ...options.headers } });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.message || '无法完成资料请求。');
  }
  return response;
}

export async function query<T>(user: string, path: string, body?: unknown): Promise<T> {
  const options = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  return (await call(user, path, options)).json();
}

export async function upload(user: string, file: File, key: string): Promise<UploadResult> {
  const data = new FormData();
  data.append('file', file);
  return (await call(user, '/uploads', { method: 'POST', headers: { 'Idempotency-Key': key }, body: data })).json();
}

export async function download(user: string, id: string, filename: string) {
  const response = await call(user, '/uploads/' + id + '/original');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
