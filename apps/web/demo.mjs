// Local, read-only host for the portable demo. No npm dependencies or backend.
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';

const types = new Map([
  ['index.html', 'text/html'],
  ['demo.css', 'text/css'],
  ['player.js', 'text/javascript'],
  ['recording.js', 'text/javascript'],
  ['integration.js', 'text/javascript'],
  ['scene.js', 'text/javascript'],
]);
const server = createServer(async (req, res) => {
  const name = req.url === '/' ? 'index.html' : req.url.slice(1);
  if (!types.has(name) || !['GET', 'HEAD'].includes(req.method)) {
    res.writeHead(404).end();
    return;
  }
  try {
    const body = await readFile(new URL('./public/demo/' + name, import.meta.url));
    res.writeHead(200, { 'Content-Type': types.get(name) + '; charset=utf-8', 'Cache-Control': 'no-store' });
    res.end(body);
  } catch {
    res.writeHead(404).end('Missing demo file: ' + name);
  }
});
server.listen(Number(process.env.CLEARWAY_DEMO_PORT ?? 4174), '127.0.0.1', () => {
  console.log('ClearWay offline demo · http://127.0.0.1:' + server.address().port + '/');
});
