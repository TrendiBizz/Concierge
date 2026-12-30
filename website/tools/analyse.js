(() => {
 const form = document.getElementById('analyse');
 const out = document.getElementById('analysis');
 form.addEventListener('input', () => out.replaceChildren());
 function line(parent, tag, value) {
   const el = document.createElement(tag);
   el.textContent = value;
   parent.append(el);
   return el;
 }
 function schema(parent, raw) {
   let parsed;
   try { parsed = JSON.parse(raw); }
   catch { line(parent,'p','Invalid JSON syntax. Check quotes, commas and brackets.'); return; }
   const stack = [parsed], counts = new Map(), warnings = new Set();
   const rules = new Map(Object.entries({
     Organization:['name','url'],SoftwareApplication:['name','applicationCategory'],
     Article:['headline'],FAQPage:['mainEntity'],Question:['name','acceptedAnswer'],
     Answer:['text'],Offer:['price','priceCurrency'],Product:['name'],Service:['name']
   }));
   while (stack.length) {
     const item = stack.pop();
     if (!item || typeof item !== 'object') continue;
     for (const entry of Object.values(item)) if (entry && typeof entry === 'object') stack.push(entry);
     for (const type of [item['@type']].flat()) {
       if (typeof type !== 'string' || !type.trim()) continue;
       counts.set(type,(counts.get(type)||0)+1);
       for (const k of rules.get(type)||[]) {
         if (item[k] == null || !String(item[k]).trim()) warnings.add(type+' · review missing '+k);
       }
     }
   }
   line(parent,'p',counts.size ? 'JSON-LD types · '+Array.from(counts,([k,v])=>k+' × '+v).join(', ') : 'No @type found in this JSON.');
   for (const w of warnings) line(parent,'p',w);
 }
 function inspect(raw, label, metrics) {
   const panel = document.createElement('article');
   panel.className = 'card';
   out.append(panel);
   line(panel,'h2',label);
   if (!raw.startsWith('<') && form.dataset.tool==='structured-data-check') return schema(panel,raw);
   const template = document.createElement('template');
   template.innerHTML = raw;
   const doc=template.content;
   const blocks=Array.from(doc.querySelectorAll('script[type="application/ld+json" i]'),x=>x.textContent);
   if (form.dataset.tool==='competitor-comparison') {
     metrics.set('Title', line(panel,'h3',doc.querySelector('title')?.textContent || 'Missing title').textContent);
     metrics.set('Description', line(panel,'p',doc.querySelector('meta[name="description" i]')?.content || 'Missing description').textContent);
     metrics.set('Canonical',doc.querySelector('link[rel~="canonical" i]')?.getAttribute('href') || 'Missing');
     line(panel,'p','Canonical · '+(doc.querySelector('link[rel~="canonical" i]')?.getAttribute('href')||'Missing'));
     doc.querySelectorAll('title,script,style,template,noscript,[hidden]').forEach(n=>n.remove());
     const words=Array.from((doc.querySelector('main')||doc).childNodes,n=>n.textContent).join(' ').match(/[\p{L}\p{N}]+/gu)||[];
     line(panel,'p','Approximate words · '+words.length+' · Links · '+doc.querySelectorAll('a[href]').length);
     const heads=doc.querySelectorAll('h1,h2,h3');
     metrics.set('Approximate words',words.length);
     metrics.set('Links',doc.querySelectorAll('a[href]').length);
     metrics.set('Headings',heads.length);
     Array.from(heads).slice(0,50).forEach((h,i)=>metrics.set('Heading '+(i+1),h.tagName+' · '+h.textContent.trim()));
     line(panel,'p','Headings · '+heads.length);
     Array.from(heads).slice(0,50).forEach(h=>line(panel,'p',h.tagName+' · '+h.textContent.trim()));
   }
   const start = panel.children.length;
   if (!blocks.length) line(panel,'p','No JSON-LD scripts found.');
   blocks.forEach(b=>schema(panel,b));
   metrics.set('Structured data',Array.from(panel.children).slice(start).map(el=>el.textContent).join(' | '));
 }
 form.onsubmit = e => {
   e.preventDefault();
   out.replaceChildren();
   if (form.dataset.tool==='ai-receptionist-roi-calculator') {
     const [calls,missed,recovery,close,value,hours,rate,cost] = Array.from(form.querySelectorAll('input'),x=>x.valueAsNumber);
     const income = calls*missed*recovery*close/1e6*value*52/12;
     const time = hours*rate*52/12;
     const net = income+time-cost;
     if(!Number.isFinite(net*1200/cost)) return line(out,'p','Use smaller figures.');
     line(out,'h2','Estimated return');
     line(out,'p','Monthly recovered value '+income.toFixed(2)+' · Admin time value '+time.toFixed(2));
     line(out,'p','Monthly net '+net.toFixed(2)+' · Annual net '+(net*12).toFixed(2));
     line(out,'p','Monthly and annual ROI '+(100*net/cost).toFixed(1)+'% assuming steady volume. Time saved may not translate into cash.');
     const rows = Array.from(form.querySelectorAll('input'),input=>[input.labels[0].textContent.trim(),input.valueAsNumber]);
     window.trendiReport(out,'Download ROI report','receptionist-roi',[
       ['Estimate','Value'], ...rows,
       ['Monthly recovered value',Number(income.toFixed(2))],['Monthly admin time value',Number(time.toFixed(2))],
       ['Monthly net',Number(net.toFixed(2))],['Annual net',Number((net*12).toFixed(2))],
       ['ROI (%)',Number((100*net/cost).toFixed(1))],['Assumption','Steady volume. Time saved may not translate into cash.']
     ]);
   } else {
     const pages = Array.from(form.querySelectorAll('textarea'),(field,i)=>{
       const metrics = new Map();
       inspect(field.value.trim(),i?'Comparison page':'Your results',metrics);
       return metrics;
     });
     if (form.dataset.tool==='competitor-comparison') {
       const keys = new Set(pages.flatMap(page=>Array.from(page.keys())));
       window.trendiReport(out,'Download comparison','page-comparison',[
         ['Measure','Your page','Comparison page'], ...Array.from(keys,key=>[key,...pages.map(page=>page.get(key))])
       ]);
     }
   }
 };
})();
