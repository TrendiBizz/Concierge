(() => {
  const roi = document.querySelector('#return-check');
  if (roi) roi.onsubmit = e => {
    e.preventDefault();
    const [jobs, margin, fees] = Array.from(roi.querySelectorAll('input'), n => Math.round(n.valueAsNumber * 100));
    const cost = 19900 + fees;
    const net = jobs / 100 * margin - cost;
    roi.querySelector('output').textContent =
      'Monthly net US$' + (net / 100).toFixed(2) + ' · Return on monthly cost ' +
      (100 * net / cost).toFixed(1) + '% · Jobs to break even ' + Math.ceil(cost / margin);
  };
  const review = document.querySelector('#page-review');
  if (!review) return;
  review.onsubmit = event => {
    event.preventDefault();
    const out = document.querySelector('#review-results');
    out.replaceChildren();
    Array.from(review.querySelectorAll('textarea')).forEach((field, i) => {
      if (!field.value.trim()) return;
      // Template contents remain inert, including scripts, images and frames.
      const template = document.createElement('template');
      template.innerHTML = field.value;
      const doc = template.content;
      const all = selector => Array.from(doc.querySelectorAll(selector));
      const line = (tag, text) => {
        const el = document.createElement(tag);
        el.textContent = text;
        out.append(el);
      };
      line('h3', i ? 'Comparison page' : 'Your page');
      line('p', 'Title · ' + (doc.querySelector('title')?.textContent || 'Missing'));
      line('p', 'Description · ' + (doc.querySelector('meta[name="description"]')?.content || 'Missing'));
      const canonical = doc.querySelector('link[rel="canonical"]')?.getAttribute('href');
      line('p', 'Canonical · ' + (canonical || 'Missing'));
      const blocked = all('meta[name="robots"],meta[name="googlebot"]').some(m => /\b(noindex|none)\b/i.test(m.content));
      line('p', blocked ? 'Indexing warning · A robots tag blocks indexing.' : 'No blocking robots meta tag detected. Check HTTP headers separately.');
      const count = all('h1').length;
      line('p', 'Content structure · ' + count + ' main headings, ' + all('h2').length + ' section headings. ' +
        (count === 1 ? 'Check that the main heading answers the visitor’s question.' : 'Make the main topic easy to identify.'));
      const actions = all('button,a[href],input[type=submit]').filter(a => /book|try|contact|quote|call|sign up|trial|buy/i.test(a.textContent || a.value || a.getAttribute('aria-label') || ''));
      line('p', 'Conversion check · ' + actions.length + ' English action labels detected. ' +
        (actions.length ? 'Check that the next step is clear on mobile.' : 'Consider a clear booking or contact link.'));
      const blocks = all('script[type="application/ld+json"]');
      if (!blocks.length) line('p','No JSON-LD found. Add accurate entity details if appropriate.');
      blocks.forEach((b, n) => {
        const label = 'JSON-LD ' + (n + 1) + ' · ';
        try {
          const obj = JSON.parse(b.textContent);
          const nodes = [obj].flat().flatMap(v => v?.['@graph'] || v);
          const types = nodes.flatMap(v => v?.['@type'] || []).filter(t => typeof t === 'string');
          line('p', label + (types.length ? types.join(', ') : 'Missing entity type') +
            (nodes.some(v => !v?.['@type']) ? ' · Check untyped entries' : ''));
        } catch { line('p', label + 'Invalid JSON syntax'); }
      });
      line('p','AI readability · ' + all('article,main').length + ' main or article regions and ' +
        all('time[datetime]').length + ' machine-readable dates. Check that facts, authors and sources are visible in the text.');
    });
  };
})();
