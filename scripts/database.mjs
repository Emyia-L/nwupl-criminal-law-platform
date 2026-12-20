import { existsSync } from 'node:fs';
import path from 'node:path';
import EmbeddedPostgres from 'embedded-postgres';
import { root, loadConfiguration, validPort } from './common.mjs';

loadConfiguration();
const dbname = process.env.POSTGRES_DB || 'criminal_demo';
const user = process.env.POSTGRES_USER || 'criminal_demo';
if (![dbname, user].every(name => /^[a-z_][a-z0-9_]{0,62}$/.test(name))) throw new Error('本地数据库和用户名仅支持小写字母、数字与下划线。');
if (!process.env.POSTGRES_PASSWORD) throw new Error('数据库口令未配置，请执行 npm run setup。');
if (process.env.POSTGRES_HOST !== '127.0.0.1') throw new Error('本地数据库启动模式只允许127.0.0.1。外部数据库请设置 DB_MODE=external。');
const port = validPort(process.env.POSTGRES_PORT, 55432);
const directory = path.join(root, 'var', 'postgres');
const pg = new EmbeddedPostgres({
  databaseDir: directory, user, password: process.env.POSTGRES_PASSWORD, port,
  authMethod: 'scram-sha-256', persistent: true, createPostgresUser: false,
  autoRehydrateSymlinks: true,
  initdbFlags: ['--encoding=UTF8', '--locale=C'],
  postgresFlags: ['-h', '127.0.0.1'],
  onLog: () => {}, onError: () => {},
});
let stopping = false;
let keepAlive;
async function stop() {
  if (stopping) return;
  stopping = true;
  clearInterval(keepAlive);
  try { await pg.stop(); } catch { /* Nothing to stop if startup did not finish. */ }
  if (process.connected) process.disconnect();
  process.exitCode = 0;
}
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
process.on('message', message => { if (message?.type === 'stop') void stop(); });
if (process.send) process.on('disconnect', stop);

try {
  if (!existsSync(path.join(directory, 'PG_VERSION'))) await pg.initialise();
  await pg.start();
  const client = pg.getPgClient('postgres', '127.0.0.1');
  try {
    await client.connect();
    const result = await client.query('SELECT 1 FROM pg_database WHERE datname = $1', [dbname]);
    if (!result.rowCount) await pg.createDatabase(dbname);
  } finally { await client.end(); }
  console.log(`[database] PostgreSQL ready at 127.0.0.1:${port} (${dbname}). Data stays in var/postgres.`);
  process.send?.({ type: 'ready' });
  // Keep the controlling process alive so it owns a graceful shutdown boundary.
  keepAlive = setInterval(() => {}, 60000);
} catch (error) {
  console.error(`[database] Startup failed (${error?.name || 'Error'}). Check the configured port, credentials and local data directory.`);
  process.send?.({ type: 'failed' });
  try { await pg.stop(); } catch { /* Keep persistent files for diagnosis. */ }
  if (process.connected) process.disconnect();
  process.exitCode = 1;
}
