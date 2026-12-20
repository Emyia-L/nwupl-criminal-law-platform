import { execute, python } from './common.mjs';

await execute(python, ['-m', 'tools.verify_model_runtime', ...process.argv.slice(2)]);
