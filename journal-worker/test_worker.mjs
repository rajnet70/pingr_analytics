import assert from 'node:assert/strict';
import worker, { sign, safeEqual } from './worker.js';

// 1) Binance's published signing example
const secret = 'NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j';
const query = 'symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559';
assert.equal(await sign(secret, query), 'c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71');
console.log('ok signing matches the Binance example');

// 2) constant-time compare
assert.ok(safeEqual('abc123', 'abc123'));
assert.ok(!safeEqual('abc123', 'abc124'));
assert.ok(!safeEqual('', ''));
console.log('ok token compare');

// 3) routing, auth, and mocked Binance
const env = { ACCESS_TOKEN: 'tok', BINANCE_KEY: 'k', BINANCE_SECRET: 's' };
const calls = [];
globalThis.fetch = async (u, opts) => {
  calls.push({ u: String(u), opts });
  const url = new URL(String(u));
  const ok = (body, status = 200) => new Response(JSON.stringify(body), { status });
  if (url.pathname === '/fapi/v1/ping') return ok({});
  if (url.pathname === '/fapi/v2/positionRisk') return ok([
    { symbol: 'USELESSUSDT', positionAmt: '442.0', entryPrice: '0.09339', markPrice: '0.09477', unRealizedProfit: '0.62', liquidationPrice: '0.0852', leverage: '10', marginType: 'cross' },
    { symbol: 'BTCUSDT', positionAmt: '0', entryPrice: '0', markPrice: '1', unRealizedProfit: '0', liquidationPrice: '0', leverage: '10', marginType: 'cross' }]);
  if (url.pathname === '/fapi/v1/income') return ok([
    { symbol: 'USELESSUSDT', incomeType: 'COMMISSION', income: '-0.02' },
    { symbol: 'USELESSUSDT', incomeType: 'REALIZED_PNL', income: '0.40' },
    { symbol: 'USELESSUSDT', incomeType: 'FUNDING_FEE', income: '-0.01' },
    { symbol: '', incomeType: 'TRANSFER', income: '5' }]);
  if (url.pathname === '/fapi/v1/userTrades') return ok([
    { id: 99, symbol: 'USELESSUSDT', side: 'BUY', positionSide: 'BOTH', price: '0.09339', qty: '442', quoteQty: '41.9', realizedPnl: '0', commission: '0.02', commissionAsset: 'USDT', maker: false, time: 1, orderId: 7 }]);
  return ok({ code: -1, msg: 'x' }, 400);
};
const get = (path, headers = {}) => worker.fetch(new Request('https://w.example' + path, { headers }), env);

assert.equal((await get('/ping')).status, 401);                                   // no token
assert.equal((await get('/ping', { 'X-Access-Token': 'bad' })).status, 401);      // bad token
const ping = await (await get('/ping', { 'X-Access-Token': 'tok' })).json();
assert.deepEqual([ping.ok, ping.binance_status], [true, 200]);
const pos = await (await get('/positions?token=tok')).json();
assert.equal(pos.positions.length, 1);
assert.equal(pos.positions[0].side, 'LONG');
const tr = await (await get('/trades?days=30', { 'X-Access-Token': 'tok' })).json();
assert.equal(tr.days, 7);                                                          // capped
assert.deepEqual(tr.symbols, ['USELESSUSDT']);
assert.equal(tr.fills.length, 1);
assert.equal(tr.fills[0].id, '99');
assert.ok(Math.abs(tr.totals.USELESSUSDT.realizedPnl - 0.4) < 1e-9);
assert.ok(calls.some(c => c.u.includes('signature=') && c.opts && c.opts.headers['X-MBX-APIKEY'] === 'k'));
assert.ok(!JSON.stringify(tr).includes('"k"') && !JSON.stringify(tr).includes('BINANCE_SECRET'));
assert.equal((await get('/nope?token=tok')).status, 404);
assert.equal((await worker.fetch(new Request('https://w.example/ping', { method: 'POST' }), env)).status, 405);
assert.equal((await worker.fetch(new Request('https://w.example/ping', { method: 'OPTIONS' }), env)).status, 204);
console.log('ok routes, auth, caps, no key leak');

// 4) Binance error is passed back without secrets (e.g. 451 geo block)
globalThis.fetch = async () => new Response(JSON.stringify({ code: 0, msg: 'Service unavailable from a restricted location' }), { status: 451 });
const e = await get('/positions?token=tok');
const eb = await e.json();
assert.equal(e.status, 502);
assert.equal(eb.status, 451);
console.log('ok Binance error passed back');

// 5) missing keys
const r = await worker.fetch(new Request('https://w.example/trades?token=tok'), { ACCESS_TOKEN: 'tok' });
assert.equal(r.status, 500);
console.log('ok missing keys reported');

// 6) storage API
const store = new Map();
const kv = { get: async k => store.has(k) ? store.get(k) : null, put: async (k, v) => { store.set(k, v); } };
const env2 = { ACCESS_TOKEN: 'tok', JOURNAL: kv };
const rq = (path, method, body, tok = 'tok') => worker.fetch(new Request('https://w.example' + path, { method, body, headers: { 'X-Access-Token': tok } }), env2);
assert.equal((await rq('/api/data', 'GET', undefined, 'bad')).status, 401);
assert.equal((await rq('/api/fills', 'PUT', '{}', 'bad')).status, 401);
let d = await (await rq('/api/data', 'GET')).json();
assert.deepEqual([d.ok, d.fills, d.meta], [true, {}, null]);
assert.equal((await rq('/api/fills', 'PUT', JSON.stringify({ a: { id: 'a', p: 1 } }))).status, 200);
assert.equal((await rq('/api/meta', 'PUT', JSON.stringify({ tags: { x: 'real' } }))).status, 200);
d = await (await rq('/api/data', 'GET')).json();
assert.equal(d.fills.a.p, 1); assert.equal(d.meta.tags.x, 'real');
assert.equal((await rq('/api/meta', 'PUT', 'not json')).status, 400);
assert.equal((await rq('/api/meta', 'PUT', '[1]')).status, 400);
assert.equal((await rq('/api/other', 'GET')).status, 404);
assert.equal((await rq('/ping', 'PUT', '{}')).status, 405);
const r6 = await worker.fetch(new Request('https://w.example/api/data', { headers: { 'X-Access-Token': 'tok' } }), { ACCESS_TOKEN: 'tok' });
assert.equal(r6.status, 500);
console.log('ok storage API: auth, save, load, bad input');
console.log('ALL TESTS PASSED');
