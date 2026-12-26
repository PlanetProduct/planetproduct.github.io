// Renders the lists in ai/<section>/README.md as a MarkMap tree and as a readable list. Edit those files, not this one.
(async () => {
  const { base, sections } = document.body.dataset;
  const mapEl = document.getElementById('map'), listEl = document.getElementById('list'), names = sections.split(' ');
  const { Transformer, Markmap, deriveOptions } = window.markmap;
  const t = new Transformer();
  t.md.options.highlight = null; // MarkMap's own highlighter drops <placeholders> from ``` blocks; without it they are shown as typed
  t.md.renderer.rules.link_open = (tokens, i, o, env, self) => {
    if (/^https?:/.test(tokens[i].attrGet('href'))) { tokens[i].attrSet('target', '_blank'); tokens[i].attrSet('rel', 'noopener'); }
    return self.renderToken(tokens, i, o);
  };
  const full = names.length > 1;
  const slug = s => s.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  // The tree shows headings only, so notes and full text stay in the list view.
  // A heading with copyable text (a ``` block) links to that text in the list instead.
  const headings = (md, name) => {
    let code = false; const out = [];
    for (const l of md.split('\n')) {
      if (l.startsWith('```')) {
        code = !code;
        if (code && out.length) {
          const [, hashes, text] = out.at(-1).match(/^(#+) (.*)$/), title = text.replace(/^\[([^\]]*)\]\([^)]*\)$/, '$1');
          out[out.length - 1] = `${hashes} [${title}](${full ? name + '/' : ''}#${slug(text)})`;
        }
      } else if (!code && /^#{1,6} /.test(l)) out.push(l);
    }
    return out.join('\n');
  };
  const list = md => {
    const tokens = t.md.parse(md, {}); let h;
    tokens.forEach((k, i) => { if (k.type === 'heading_open') h = i; else if (k.type === 'fence' && h !== undefined) tokens[h].attrSet('id', slug(tokens[h + 1].content)); });
    return t.md.renderer.render(tokens, t.md.options, {});
  };
  // no-cache: always check for a newer version, so visitors never see an outdated list.
  const files = await Promise.all(names.map(async n => {
    const r = await fetch(`${base}${n}/README.md`, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`${n}/README.md: ${r.status}`);
    return r.text();
  }));
  const roots = files.map((f, i) => t.transform(headings(f, names[i])).root);
  const root = full
    ? { content: 'AI Essentials', children: roots.map((r, i) => ({ ...r, content: `<a href="${names[i]}/">${r.content}</a>` })) }
    : roots[0];
  listEl.innerHTML = files.map(list).join('');
  listEl.classList.toggle('compact', names[0] !== 'prompts' || full);
  listEl.querySelectorAll('pre').forEach(pre => {
    const box = document.createElement('div'), btn = document.createElement('button');
    box.className = 'copybox'; btn.className = 'copy'; btn.type = 'button'; btn.textContent = 'Copy'; btn.setAttribute('aria-live', 'polite');
    pre.replaceWith(box); box.append(btn, pre);
    btn.onclick = async () => {
      let ok = true;
      try { await navigator.clipboard.writeText(pre.textContent.trim()); } catch { ok = false; getSelection().selectAllChildren(pre); }
      btn.textContent = ok ? 'Copied' : 'Text selected: press Ctrl/Cmd+C'; btn.classList.toggle('done', ok);
      setTimeout(() => { btn.textContent = 'Copy'; btn.classList.remove('done'); }, 2500);
    };
  });
  // Colours come from the theme block in site.css. The font must load first or the map measures text wrongly.
  const color = getComputedStyle(document.documentElement).getPropertyValue('--map-colors').split(',').map(c => c.trim());
  await Promise.all([400, 700].map(w => document.fonts.load(`${w} 16px Manrope`))).catch(() => {});
  // Opening zoom: 80% of MarkMap's defaults (0.95 and 2). Phones keep the defaults so the text stays readable.
  const zoom = matchMedia('(max-width: 700px)').matches ? 1 : 0.8;
  let mm;
  const show = async view => {
    mapEl.toggleAttribute('hidden', view !== 'map'); listEl.hidden = view !== 'list';
    document.querySelectorAll('.toggle button').forEach(b => b.setAttribute('aria-pressed', b.dataset.view === view));
    if (view === 'map') { mm ??= Markmap.create(mapEl, deriveOptions({ color, fitRatio: 0.95 * zoom, maxInitialScale: 2 * zoom, initialExpandLevel: 2, maxWidth: 320 }), root); await mm.fit(); }
  };
  document.querySelectorAll('.toggle button').forEach(b => b.onclick = () => show(b.dataset.view));
  const route = async () => {
    const target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    await show(target || matchMedia('(max-width: 700px)').matches ? 'list' : 'map');
    listEl.querySelector('.target')?.classList.remove('target');
    if (target) { target.classList.add('target'); target.scrollIntoView(); }
  };
  // Clicking the same prompt again doesn't change the address, so handle the click too.
  mapEl.addEventListener('click', e => { if (e.target.closest('a')?.getAttribute('href') === location.hash) route(); });
  addEventListener('hashchange', route);
  await route();
  document.body.dataset.ready = 'yes';
})().catch(e => {
  document.body.dataset.error = e.message;
  const l = document.getElementById('list'); l.hidden = false;
  l.textContent = 'The list could not be loaded. Please refresh the page to try again.';
});
