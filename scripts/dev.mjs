import { fork, spawn } from 'node:child_process';
import path from 'node:path';
import { root, python, loadConfiguration, validPort, execute } from './common.mjs';

loadConfiguration();
const mode = process.env.DB_MODE || 'local';
if (!['local', 'external'].includes(mode)) throw new Error('DB_MODE 必须为 local 或 external。');
const apiPort = validPort(process.env.API_PORT, 8000);
const webPort = validPort(process.env.WEB_PORT, 5173);
if (apiPort === webPort) throw new Error('API_PORT 和 WEB_PORT 不能相同。');
const children = [];
let database;
let stopping = false;

function terminate(child) {
  if (child.exitCode !== null || !child.pid) return;
  if (process.platform === 'win32') {
    // Only terminate trees created and tracked by this launcher.
    spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
  } else child.kill('SIGTERM');
}

async function shutdown(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) if (child !== database) terminate(child);
  if (database && database.exitCode === null) {
    database.send?.({ type: 'stop' });
    await Promise.race([
      new Promise(resolve => database.once('exit', resolve)),
      new Promise(resolve => setTimeout(resolve, 5000)),
    ]);
    terminate(database);
  }
  process.exit(code);
}

function track(child, label) {
  children.push(child);
  child.on('error', () => { console.error(`[${label}] 启动失败。`); void shutdown(1); });
  child.on('exit', code => {
    if (!stopping) { console.error(`[${label}] 已退出 (${code})，停止其他本次启动进程。`); void shutdown(code || 1); }
  });
  return child;
}

process.on('SIGINT', () => { void shutdown(); });
process.on('SIGTERM', () => { void shutdown(); });

try {
  if (mode === 'local') {
    database = track(fork(path.join(root, 'scripts/database.mjs'), [], {
      cwd: root, stdio: ['ignore', 'inherit', 'inherit', 'ipc'], windowsHide: true,
    }), 'database');
    await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('本地数据库启动超时。')), 90000);
      database.on('message', message => {
        if (message?.type === 'ready') { clearTimeout(timeout); resolve(); }
        if (message?.type === 'failed') { clearTimeout(timeout); reject(new Error('本地数据库启动失败。')); }
      });
    });
  }
  if (process.argv.includes('--prepare')) {
    await execute(python, ['-m', 'alembic', 'upgrade', 'head']);
    await execute(python, ['-m', 'tools.import_seed']);
    await execute(python, ['-m', 'tools.material_library', 'import']);
  }
  track(spawn(python, ['-m', 'tools.run_api'], { cwd: root, stdio: 'inherit', windowsHide: true }), 'api');
  track(spawn(process.execPath, [path.join(root, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', String(webPort), '--strictPort'],
    { cwd: path.join(root, 'apps/web'), stdio: 'inherit', windowsHide: true }), 'web');
  console.log(`\n前端 http://127.0.0.1:${webPort}\nAPI文档 http://127.0.0.1:${apiPort}/docs\n按 Ctrl+C 停止本次启动的服务；数据库文件保留。\n`);
} catch (error) {
  console.error(error instanceof Error ? error.message : '开发服务启动失败。');
  await shutdown(1);
}
