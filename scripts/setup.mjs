import { execute, python } from './common.mjs';

try {
  await execute('uv', ['sync', '--locked']);
  await execute(python, ['-m', 'tools.bootstrap_environment']);
  console.log('开发环境已准备。执行 npm run dev 启动工作台。');
} catch (error) {
  console.error(error instanceof Error ? error.message : 'Setup failed.');
  process.exitCode = 1;
}
