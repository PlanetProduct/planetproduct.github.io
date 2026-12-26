// Called by lists.py test. Args: browser port, base address, {page: {count: headings expected in its list, blocks: its copyable texts}}. Each page gets its own tab, all at once.
const [port, base, wantJson] = process.argv.slice(2), want = JSON.parse(wantJson);
async function check([page, { count, blocks }]) {
  const tab = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json();
  const ws = new WebSocket(tab.webSocketDebuggerUrl); await new Promise((r, no) => { ws.onopen = r; ws.onerror = no; });
  let id = 0, s = {}; const waiting = {}, errors = [];
  ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) waiting[d.id](d.result); else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.text); };
  const call = (method, params = {}) => new Promise(r => { waiting[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
  const run = async e => (await call('Runtime.evaluate', { expression: e, returnByValue: true }))?.result?.value;
  await call('Runtime.enable'); await call('Page.enable'); await call('Network.enable'); await call('Network.setCacheDisabled', { cacheDisabled: true });
  await call('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await call('Page.navigate', { url: base + page });
  for (let i = 0; i < 80; i++) {
    await new Promise(r => setTimeout(r, 250));
    s = JSON.parse(await run(`JSON.stringify({here: location.href === ${JSON.stringify(base + page)}, ready: document.body?.dataset.ready, error: document.body?.dataset.error, map: document.querySelectorAll('.markmap-node').length, list: document.querySelectorAll('#list :is(h1,h2,h3,h4,h5,h6)').length, blocks: [...document.querySelectorAll('#list pre')].map(p => p.textContent.trim())})`) ?? '{}');
    if (s.here && (s.ready || s.error)) break;
  }
  const exact = JSON.stringify([...(s.blocks ?? [])].sort()) === JSON.stringify([...blocks].sort());
  const good = exact && s.ready === 'yes' && s.map > 1 && s.list === count && !errors.length;
  console.log(`${good ? 'ok  ' : 'FAIL'} /${page}  list ${s.list}/${count}, map ${s.map}` + (exact ? '' : '  copyable text differs from the list file') + (s.error || errors.length ? `  ${s.error ?? ''} ${errors.join('; ')}` : ''));
  return good;
}
const results = await Promise.all(Object.entries(want).map(check));
process.exit(results.every(Boolean) ? 0 : 1);
