import { execute, python, loadConfiguration } from './common.mjs';
try {
  loadConfiguration();
  await execute(python, ['-m', 'tools.run_api']);
} catch (error) {
  console.error(error instanceof Error ? error.message : 'API failed.');
  process.exitCode = 1;
}
