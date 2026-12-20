import { execute, python } from './common.mjs';

const commands = {
  migrate: ['-m', 'alembic', 'upgrade', 'head'],
  seed: ['-m', 'tools.import_seed'],
  check: ['-m', 'tools.verify_storage'],
};
const command = commands[process.argv[2]];
if (!command) throw new Error('Unknown storage command');
await execute(python, [...command, ...process.argv.slice(3)]);
