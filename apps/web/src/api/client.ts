export type DatabaseStatus = {
  status: 'ok' | 'unavailable' | 'not_configured';
  server_version: string | null;
  vector_available: boolean;
  vector_installed: boolean;
};

export type SystemStatus = {
  name: string;
  version: string;
  phase: string;
  database: DatabaseStatus;
  modules: { id: string; name: string; route: string; state: 'planned' | 'available'; task: string }[];
  notice: string;
};

export async function getSystemStatus(signal: AbortSignal): Promise<SystemStatus> {
  const response = await fetch('/api/v1/system', {
    signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw new Error('暂时无法连接服务，请检查服务是否启动后重试。');
  const body: SystemStatus = await response.json();
  if (!body.database || !Array.isArray(body.modules)) throw new Error('服务响应格式异常，请稍后重试。');
  return body;
}
