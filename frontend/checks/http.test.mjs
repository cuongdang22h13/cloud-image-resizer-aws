import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'node:http';
import { fetchWithTimeout } from '../src/lib/http.ts';

let server;
let base;
before(async () => {
    server = createServer((req, res) => {
        if (req.url === '/hang') return;
        if (req.url === '/stalled-body') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.flushHeaders();
            res.write('{');
            return;
        }
        res.writeHead(req.url === '/bad' ? 400 : 200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ status: req.url === '/bad' ? 'invalid' : 'ok' }));
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    base = `http://127.0.0.1:${server.address().port}`;
});
after(async () => {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
});
test('returns successful API JSON and HTTP errors without hiding the status', async () => {
    const ok = await fetchWithTimeout(`${base}/ok`, {}, 2000);
    assert.equal(ok.status, 200);
    assert.deepEqual(await ok.json(), { status: 'ok' });
    const bad = await fetchWithTimeout(`${base}/bad`, {}, 2000);
    assert.equal(bad.status, 400);
    assert.deepEqual(await bad.json(), { status: 'invalid' });
});
test('aborts a server that never sends headers', async () => {
    await assert.rejects(fetchWithTimeout(`${base}/hang`, {}, 100), /quá thời gian chờ/);
});
test('aborts a response that stalls after sending headers', async () => {
    await assert.rejects(fetchWithTimeout(`${base}/stalled-body`, {}, 100), /quá thời gian chờ/);
});
