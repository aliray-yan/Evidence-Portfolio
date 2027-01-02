// The analysis libraries live in backend/.venv, so nothing is installed system-wide.
//   node scripts/python.mjs --setup       create the environment and install requirements
//   node scripts/python.mjs <args...>     run that environment's Python
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const backend = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'backend');
const local = path.join(backend, '.venv', ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python']));
const system = process.env.PYTHON_BIN ?? (process.platform === 'win32' ? 'python' : 'python3');
const run = (binary, args) => {
  const result = spawnSync(binary, args, { stdio: 'inherit', windowsHide: true });
  if (result.error) console.error(`Could not start ${binary}: ${result.error.message}`);
  return result.status ?? 1;
};
const args = process.argv.slice(2);
if (args[0] === '--setup') {
  if (!existsSync(local) && run(system, ['-m', 'venv', path.join(backend, '.venv')]) !== 0) {
    console.error('Python 3.11 or newer is needed for Dimension-aware analysis. Install it, or set PYTHON_BIN, then run npm run setup again.');
    process.exit(1);
  }
  process.exit(run(local, ['-m', 'pip', 'install', '--disable-pip-version-check', '-r', path.join(backend, 'requirements.txt')]));
}
process.exit(run(existsSync(local) ? local : system, args));
