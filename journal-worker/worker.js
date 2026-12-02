// Pingr Journal API - read-only Binance Futures trade reader (Cloudflare Worker)
//
// SECRETS to add in Cloudflare (Worker > Settings > Variables and Secrets > Add, type "Secret"):
//   BINANCE_KEY     read-only Binance API key ("Enable Reading" only, nothing else)
//   BINANCE_SECRET  its secret
//   ACCESS_TOKEN    a long random string you make up; the Journal sends it so only you can call this Worker
//
// Endpoints (all need the access token, as header X-Access-Token or ?token=...):
//   GET /ping               checks the Worker is alive and Binance accepts requests from it (no keys used)
//   GET /positions          your open futures positions
//   GET /trades?days=3      your fills for the last N days (1 to 7) with realized profit and fees
//
// This Worker never places orders, never moves money and never returns your API key.

const BASE = 'https://fapi.binance.com';
const MAX_DAYS = 7;
const MAX_SYMBOLS = 15;
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'X-Access-Token, Content-Type',
  'Access-Control-Allow-Methods': 'GET, PUT, OPTIONS',
};

export function toHex(buf) {
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

export async function sign(secret, query) {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return toHex(await crypto.subtle.sign('HMAC', key, enc.encode(query)));
}

export function safeEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length || a.length === 0) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...CORS },
  });
}

async function binance(env, path, params = {}) {
  const q = new URLSearchParams({ ...params, recvWindow: '10000', timestamp: String(Date.now()) }).toString();
  const sig = await sign(env.BINANCE_SECRET, q);
  const res = await fetch(BASE + path + '?' + q + '&signature=' + sig, { headers: { 'X-MBX-APIKEY': env.BINANCE_KEY } });
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch (e) { data = { raw: text.slice(0, 200) }; }
  if (!res.ok) {
    const err = new Error('binance_' + res.status);
    err.status = res.status;
    err.detail = { code: data.code, msg: data.msg || data.raw || null };
    throw err;
  }
  return data;
}

async function handlePing(request) {
  const hosts = ['fapi.binance.com', 'fapi1.binance.com', 'fapi2.binance.com', 'fapi3.binance.com', 'fapi4.binance.com'];
  const tries = await Promise.all(hosts.map(async h => {
    const t0 = Date.now();
    try {
      const res = await fetch('https://' + h + '/fapi/v1/ping');
      const body = (await res.text()).slice(0, 120);
      return { host: h, status: res.status, ms: Date.now() - t0, body: res.ok ? undefined : body };
    } catch (e) {
      return { host: h, status: 0, error: String(e && e.message || e).slice(0, 100) };
    }
  }));
  const first = tries[0];
  const working = tries.find(t => t.status === 200);
  return json({
    ok: !!working, binance_status: first.status, ms: first.ms, working_host: working ? working.host : null,
    worker_location: (request.cf && request.cf.colo) || null, tries,
    note: first.status === 451 ? 'Binance blocks requests from this location (451).' : undefined,
  });
}

async function handlePositions(env) {
  const rows = await binance(env, '/fapi/v2/positionRisk');
  const open = rows.filter(p => Math.abs(parseFloat(p.positionAmt)) > 0).map(p => ({
    symbol: p.symbol,
    side: parseFloat(p.positionAmt) > 0 ? 'LONG' : 'SHORT',
    size: Math.abs(parseFloat(p.positionAmt)),
    entryPrice: parseFloat(p.entryPrice),
    markPrice: parseFloat(p.markPrice),
    unrealizedProfit: parseFloat(p.unRealizedProfit),
    liquidationPrice: parseFloat(p.liquidationPrice),
    leverage: parseInt(p.leverage, 10),
    marginType: p.marginType,
  }));
  return json({ ok: true, positions: open });
}

async function handleTrades(env, url) {
  let days = parseInt(url.searchParams.get('days') || '3', 10);
  if (!(days >= 1)) days = 3;
  if (days > MAX_DAYS) days = MAX_DAYS;
  const end = Date.now();
  const start = end - days * 24 * 3600 * 1000;

  // 1) which symbols did you trade? (income covers all symbols in one call)
  const income = await binance(env, '/fapi/v1/income', { startTime: String(start), endTime: String(end), limit: '1000' });
  const symbols = [...new Set(income.map(r => r.symbol).filter(Boolean))].slice(0, MAX_SYMBOLS);

  // 2) fills per symbol
  const perSymbol = await Promise.all(symbols.map(sym =>
    binance(env, '/fapi/v1/userTrades', { symbol: sym, startTime: String(start), endTime: String(end), limit: '1000' })
      .then(rows => rows.map(f => ({
        id: String(f.id), symbol: f.symbol, side: f.side, positionSide: f.positionSide,
        price: parseFloat(f.price), qty: parseFloat(f.qty), quoteQty: parseFloat(f.quoteQty),
        realizedPnl: parseFloat(f.realizedPnl), commission: parseFloat(f.commission),
        commissionAsset: f.commissionAsset, maker: !!f.maker, time: f.time, orderId: f.orderId,
      })))
  ));
  const fills = perSymbol.flat().sort((a, b) => a.time - b.time);

  // 3) totals per symbol from income (realized profit, fees, funding)
  const totals = {};
  for (const r of income) {
    if (!r.symbol) continue;
    const t = totals[r.symbol] || (totals[r.symbol] = { realizedPnl: 0, commission: 0, funding: 0 });
    const v = parseFloat(r.income);
    if (r.incomeType === 'REALIZED_PNL') t.realizedPnl += v;
    else if (r.incomeType === 'COMMISSION') t.commission += v;
    else if (r.incomeType === 'FUNDING_FEE') t.funding += v;
  }
  return json({ ok: true, days, from: start, to: end, symbols, fills, totals });
}

// Journal storage (Cloudflare KV): your notes, tags, settings and saved fills. Needs the access token.
const MAX_BYTES = 8 * 1024 * 1024;
async function handleApi(request, env, url) {
  if (!env.JOURNAL) return json({ ok: false, error: 'storage_not_set' }, 500);
  try {
    if (request.method === 'GET' && url.pathname === '/api/data') {
      const [f, m] = await Promise.all([env.JOURNAL.get('fills'), env.JOURNAL.get('meta')]);
      return json({ ok: true, fills: f ? JSON.parse(f) : {}, meta: m ? JSON.parse(m) : null });
    }
    if (request.method === 'PUT' && (url.pathname === '/api/fills' || url.pathname === '/api/meta')) {
      const text = await request.text();
      if (text.length > MAX_BYTES) return json({ ok: false, error: 'too_large' }, 413);
      let v;
      try { v = JSON.parse(text); } catch (e) { return json({ ok: false, error: 'bad_json' }, 400); }
      if (v === null || typeof v !== 'object' || Array.isArray(v)) return json({ ok: false, error: 'bad_shape' }, 400);
      await env.JOURNAL.put(url.pathname === '/api/fills' ? 'fills' : 'meta', text);
      return json({ ok: true, bytes: text.length });
    }
    return json({ ok: false, error: 'not_found' }, 404);
  } catch (err) {
    return json({ ok: false, error: err.message || 'error' }, 500);
  }
}

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
    if (request.method !== 'GET' && request.method !== 'PUT') return json({ ok: false, error: 'method_not_allowed' }, 405);
    const url = new URL(request.url);
    // Public self-check: shows only yes/no and lengths, never any secret value.
    if (url.pathname === '/health') {
      const sent = request.headers.get('X-Access-Token') || url.searchParams.get('token') || '';
      return json({
        ok: true,
        access_token_set: !!env.ACCESS_TOKEN,
        access_token_length: env.ACCESS_TOKEN ? String(env.ACCESS_TOKEN).length : 0,
        binance_key_set: !!env.BINANCE_KEY,
        binance_secret_set: !!env.BINANCE_SECRET,
        token_you_sent_length: sent.length,
        token_matches: !!env.ACCESS_TOKEN && safeEqual(sent, env.ACCESS_TOKEN),
      });
    }
    const token = request.headers.get('X-Access-Token') || url.searchParams.get('token') || '';
    if (!env.ACCESS_TOKEN || !safeEqual(token, env.ACCESS_TOKEN)) return json({ ok: false, error: 'unauthorized' }, 401);
    if (url.pathname.startsWith('/api/')) return await handleApi(request, env, url);
    if (request.method !== 'GET') return json({ ok: false, error: 'method_not_allowed' }, 405);
    try {
      if (url.pathname === '/ping') return await handlePing(request);
      if (!env.BINANCE_KEY || !env.BINANCE_SECRET) return json({ ok: false, error: 'binance_keys_not_set' }, 500);
      if (url.pathname === '/positions') return await handlePositions(env);
      if (url.pathname === '/trades') return await handleTrades(env, url);
      return json({ ok: false, error: 'not_found', endpoints: ['/ping', '/positions', '/trades?days=3'] }, 404);
    } catch (err) {
      return json({ ok: false, error: err.message || 'error', status: err.status || 500, detail: err.detail || null }, 502);
    }
  },
};
