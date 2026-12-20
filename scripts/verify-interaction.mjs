import { execute, python } from './common.mjs';

await execute(python, ['-m', 'tools.verify_interaction']);
