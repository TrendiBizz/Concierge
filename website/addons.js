(async function () {
  const root = document.querySelector('[data-addons]');
  if (!root) return;
  const kind = root.dataset.addons;
  const form = root.closest('form');
  function el(parent, tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  }
  let c;
  try {
    const response = await fetch(kind === 'seo' ? '/api/onboarding/catalog/seo' : '/api/onboarding/catalog/concierge');
    if (!response.ok) throw Error();
    c = await response.json();
  } catch {
    root.textContent = 'Optional add-ons are unavailable. You can still send an enquiry.';
    return;
  }
  const key = c.storage_key;
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem(key)); } catch {}
  const selected = new Set(c.addons.filter(a => saved?.ids?.includes(a.id)).map(a => a.id));
  const answers = {};
  if (form) el(root, 'h2', kind === 'concierge' ? '2. Choose optional add-ons' : c.product_line + ' add-ons');
  el(root, 'p', kind === 'concierge'
    ? 'Every add-on here is included in Concierge at USD $199 a month. Tick the ones you want. We’ll confirm any required connections and test each one before activation.'
    : 'Tick an add-on to include it in setup. We’ll confirm pricing and any required connections before activation. Ticking a box never charges you.');
  if (form) el(root, 'p', 'Details go to Trendi, including for local installations. Leave out passwords, access keys and personal customer records.');
  const type = el(el(root, 'label', 'Business type'), 'select');
  type.add(new Option('Other / custom selection', 'other_custom'));
  for (const [id,b] of Object.entries(c.business_types)) {
    if (id !== 'other_custom') type.add(new Option(b.label, id));
  }
  type.value = saved?.type || 'other_custom';
  const query = el(el(root, 'label', 'Find an add-on'), 'input');
  query.type = 'search';
  const count = el(root, 'p');
  count.setAttribute('aria-live','polite');
  const summary = el(root,'ul');
  const dashboardId = 'executive_kpi_dashboard';
  const panel = el(root,'section');
  panel.hidden = true;
  function dashboard() {
    if (panel.childElementCount) return;
    el(panel,'h3','Executive KPI Visual Dashboard');
    el(panel,'p','Enter your own figures. These stay on this page and are cleared when you leave or untick. Connected reports and emails require separate setup.');
    const grid = el(panel,'div');
    grid.className = 'kpi-grid';
    for (const metric of ['Sales','Enquiries','Bookings','Invoices paid','Repeat customers']) {
      const card = el(grid,'article');
      function field(label, type, value) {
        const input = el(el(card,'label',label),'input');
        input.type = type;
        input.value = value;
        input.autocomplete = 'off';
        input.setAttribute('form','local-kpi-only');
        if (type === 'number') input.step = 'any';
        return input;
      }
      field('Measure','text',metric);
      const actual = field('Actual','number','');
      const target = field('Target','number','');
      const bar = el(card,'progress');
      bar.max = 100;
      bar.value = 0;
      bar.setAttribute('aria-label','Percentage of target');
      const result = el(card,'p','Enter a figure and a positive target.');
      result.setAttribute('aria-live','polite');
      actual.oninput = target.oninput = () => {
        const pct = actual.valueAsNumber / target.valueAsNumber * 100;
        const valid = target.valueAsNumber > 0 && Number.isFinite(pct);
        bar.value = valid ? Math.min(100,Math.max(0,pct)) : 0;
        result.textContent = valid ? Number(pct.toFixed(1)) + '% of target' : 'Enter a figure and a positive target.';
      };
    }
  }
  const list = el(root, 'div');
  list.className = 'addon-list';
  const drawer = el(root,'details');
  el(drawer,'summary','Browse all additional add-ons');
  const more = el(drawer,'div');
  more.className = 'addon-list';
  const next = form ? null : el(root,'a',kind === 'concierge' ? 'Continue to setup request' : 'Continue to SEO enquiry');
  if (next) next.className = 'btn';
  function update() {
    const ids = [...selected];
    count.textContent = ids.length + ' selected';
    summary.replaceChildren();
    for (const a of c.addons) if (selected.has(a.id)) el(summary,'li',a.name);
    panel.hidden = !selected.has(dashboardId);
    if (panel.hidden) panel.replaceChildren();
    else dashboard();
    try { sessionStorage.setItem(key, JSON.stringify({ids, type:type.value})); } catch {}
    if (next) next.href = kind === 'seo' ? '/seo#addon-review' : '/concierge-start#setup';
    if (form) form.addonSelection = ids.length ? {
      catalog_id:c.catalog_id, business_type:type.value, selected_addons:ids,
      intake_data:Object.fromEntries(ids.map(id => [id, answers[id] || {}]))
    } : undefined;
  }
  function render() {
    list.replaceChildren();
    more.replaceChildren();
    const b = c.business_types[type.value];
    const rank = a => selected.has(a.id) ? 0 : b.recommended_addons.includes(a.id) ? 2 :
      c.featured_global_checkboxes.includes(a.id) ? 1 : b.optional_relevant_addons.includes(a.id) ? 3 : 4;
    for (const a of [...c.addons].sort((a,b) => rank(a)-rank(b))) {
      if (!selected.has(a.id) && !(a.name+' '+a.category+' '+a.customer_outcome).toLowerCase().includes(query.value.toLowerCase())) continue;
      const primary = rank(a) < 4;
      const card = el(primary ? list : more,'article');
      el(card,'small', (c.featured_global_checkboxes.includes(a.id) ? 'Featured · ' : b.recommended_addons.includes(a.id) ? 'Recommended · ' : '') + a.category);
      const label = el(card,'label');
      const box = el(label,'input');
      box.type = 'checkbox';
      box.dataset.addonId = a.id;
      box.checked = selected.has(a.id);
      label.append(a.name);
      el(card,'p',a.customer_outcome);
      const fields = el(card,'div');
      function show() {
        fields.replaceChildren();
        if (!form || !box.checked) return;
        const data = answers[a.id] ||= {};
        for (const f of a.intake_fields) {
          const line = el(fields,'label',f.label + (f.required ? ' *' : ''));
          const input = el(line,['select','textarea'].includes(f.type) ? f.type : 'input');
          if (f.type === 'select') {
            input.add(new Option('Choose…',''));
            f.options.forEach(v => input.add(new Option(v,v)));
          } else if (input.tagName === 'INPUT') input.type = f.type;
          input.required = f.required;
          if (f.type === 'number') input.step = 'any';
          if (f.type === 'checkbox') input.checked = data[f.key] === true;
          else { input.value = data[f.key] ?? ''; input.maxLength = 600; }
          input.oninput = () => { data[f.key] = f.type === 'checkbox' ? input.checked : input.value.trim(); update(); };
        }
      }
      box.onchange = () => {
        if (box.checked) selected.add(a.id); else selected.delete(a.id);
        show(); update();
        if (box.checked && a.id === dashboardId) panel.scrollIntoView({block:'center'});

      };
      show();
    }
    drawer.hidden = !more.children.length;
    if (query.value) drawer.open = true;
    if (!list.children.length && !more.children.length) el(list,'p','No matches. Try a different search.');
    update();
  }
  type.onchange = query.oninput = render;
  if (form) form.addEventListener('reset', () => {
    selected.clear();
    for (const id of Object.keys(answers)) delete answers[id];
    setTimeout(render, 0);
  });
  render();
  if (form && location.hash === '#addon-review') root.scrollIntoView();
})();
