import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const root = fileURLToPath(new URL('../../', import.meta.url));
const env = { ...process.env };
const localSumo = join(root, '.venv', 'Lib', 'site-packages', 'sumo');
if (!env.SUMO_HOME && existsSync(join(localSumo, 'bin', 'sumo.exe'))) env.SUMO_HOME = localSumo;
if (env.SUMO_HOME) {
  const pathKey = Object.keys(env).find((k) => k.toUpperCase() === 'PATH') ?? 'PATH';
  env[pathKey] = [join(env.SUMO_HOME, 'bin'), env[pathKey]].join(delimiter);
}

const web = await createServer({
  root: join(root, 'apps', 'web'),
  server: { host: '127.0.0.1', port: 3000, strictPort: true },
});
await web.listen();
const api = spawn(
  'python',
  ['-m', 'uvicorn', 'apps.api.src.main:app', '--host', '127.0.0.1', '--port', '8000'],
  {
    cwd: root,
    stdio: 'inherit',
    windowsHide: true,
    env,
  },
);
web.printUrls();

let stopping = false;
async function stop(code) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  if (api.exitCode === null && api.pid) api.kill();
  // Windows file watchers may keep Node alive after the sockets have closed.
  const deadline = setTimeout(() => process.exit(code), 5000);
  deadline.unref();
  await web.close();
  process.exit(code);
}
api.on('error', (err) => {
  console.error(err);
  void stop(1);
});
api.on('exit', (code) => void stop(code ?? 1));
for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => void stop(0));
