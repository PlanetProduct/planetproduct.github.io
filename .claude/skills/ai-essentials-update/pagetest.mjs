// Called by lists.py test. Args: browser port, base address, {page: number of headings expected in its list}.
const [port, base, wantJson] = process.argv.slice(2), want = JSON.parse(wantJson);
const tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === 'page');
const ws = new WebSocket(tab.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let id = 0, errors = []; const waiting = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) waiting[d.id](d.result); else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.text); };
const call = (method, params = {}) => new Promise(r => { waiting[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
const run = async e => (await call('Runtime.evaluate', { expression: e, returnByValue: true })).result?.value;
await call('Runtime.enable'); await call('Page.enable'); await call('Network.enable'); await call('Network.setCacheDisabled', { cacheDisabled: true });
await call('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
let ok = true;
for (const [page, count] of Object.entries(want)) {
  errors = []; let s = {};
  await call('Page.navigate', { url: base + page });
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 250));
    s = JSON.parse(await run(`JSON.stringify({here: location.href === ${JSON.stringify(base + page)}, ready: document.body?.dataset.ready, error: document.body?.dataset.error, map: document.querySelectorAll('.markmap-node').length, list: document.querySelectorAll('#list :is(h1,h2,h3,h4,h5,h6)').length})`) ?? '{}');
    if (s.here && (s.ready || s.error)) break;
  }
  const good = s.ready === 'yes' && s.map > 1 && s.list === count && !errors.length; ok &&= good;
  console.log(`${good ? 'ok  ' : 'FAIL'} /${page}  list ${s.list}/${count}, map ${s.map}` + (s.error || errors.length ? `  ${s.error ?? ''} ${errors.join('; ')}` : ''));
}
process.exit(ok ? 0 : 1);
