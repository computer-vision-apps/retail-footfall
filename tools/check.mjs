// Runs every quality gate in order and prints a PASS/FAIL table. Stops nothing early so one run shows everything.
// Arguments are passed as arrays (no shell), so nothing is interpolated into shell code.
import { spawnSync } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';
const gates = [
  ['frontend lint', ['run', 'lint']],
  ['frontend types', ['run', 'typecheck']],
  ['frontend tests + coverage', ['run', 'test:coverage']],
  ['frontend build', ['run', 'build']],
  ['backend lint', ['run', 'lint:backend']],
  ['backend types', ['run', 'types:backend']],
  ['backend tests + coverage', ['run', 'test:backend']],
];

const results = gates.map(([name, args]) => {
  console.log(`\n=== ${name}`);
  const run = spawnSync(npm, args, { cwd: root, stdio: 'inherit', shell: process.platform === 'win32' });
  return [name, run.status === 0 ? 'PASS' : 'FAIL'];
});

console.log('\nSummary');
for (const [name, status] of results) console.log(`${status.padEnd(5)} ${name}`);
console.log('Not run here: end-to-end browser tests (npm run test:e2e) and the measured evaluation (npm run evaluate).');
process.exit(results.every(([, status]) => status === 'PASS') ? 0 : 1);