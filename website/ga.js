/* Google Analytics 4 for trendibizz.com. Loaded as an external file because the CSP allows no inline script. */
window.dataLayer = window.dataLayer || [];
// Leave out our own checks: automated browsers, and any browser opened once with ?internal=1 (undo with ?internal=0).
try {
  const flag = new URLSearchParams(location.search).get('internal');
  if (flag === '1') localStorage.setItem('trendi.internal', '1');
  if (flag === '0') localStorage.removeItem('trendi.internal');
  if (navigator.webdriver || localStorage.getItem('trendi.internal')) window['ga-disable-G-RF9KSYC84Y'] = true;
} catch { if (navigator.webdriver) window['ga-disable-G-RF9KSYC84Y'] = true; }
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-RF9KSYC84Y');

// First page in this tab. Do not save query strings, external URLs or customer data.
try {
  const key = 'trendi.entry.v1';
  if (!sessionStorage.getItem(key)) {
    const host = document.referrer ? new URL(document.referrer).hostname : '';
    const params = new URLSearchParams(location.search);
    const source = ['gclid','msclkid','utm_medium'].some(k => params.has(k)) ? 'campaign'
      : !host ? 'direct' : /(^|\.)(google\.[a-z.]+|bing\.com|duckduckgo\.com|search\.yahoo\.com)$/.test(host) ? 'search'
      : host === location.hostname ? 'internal' : 'referral';
    sessionStorage.setItem(key,JSON.stringify({source,landing:location.pathname}));
  }
} catch { /* Storage is optional. */ }

// First touch is an estimate. API independently allowlists source and public paths.
window.trendiEntry = function () {
  try {
    const v = JSON.parse(sessionStorage.getItem('trendi.entry.v1'));
    if (v && /^(campaign|direct|search|referral|internal)$/.test(v.source) &&
        /^\/[a-z0-9/-]{0,150}$/.test(v.landing)) return {entry_source:v.source,entry_landing:v.landing};
  } catch {}
  return {};
};
window.trendiLead = function (service) {
  try { gtag('event','generate_lead',{service,first_channel:window.trendiEntry().entry_source || 'unknown'}); } catch {}
};

// Fixed milestones only. Count intent separately from verified activations and sales.
(() => {
  const observed = new Set();
  function milestone(name, fields) {
    if (observed.has(name)) return;
    observed.add(name);
    if (fields) gtag('event', name, fields);
    else gtag('event', name);
  }
  if (location.pathname === '/pricing') milestone('pricing_view');
  document.addEventListener('change', event => {
    if (event.target.matches?.('input[type="checkbox"][data-addon-id]:checked')) milestone('addon_selected');
  });
  document.addEventListener('click', event => {
    const a = event.target.closest?.('a[href]');
    if (!a || a.origin !== location.origin) return;
    if (a.pathname === '/owner/trial') milestone('trial_link_click');
    if (a.pathname === '/concierge-start') milestone('setup_link_click');
    if (a.pathname === '/pricing') milestone('pricing_link_click');
  });
  document.addEventListener('click', event => {
    if (event.target.closest?.('button[data-csv-report], a[download][href^="/downloads/"]')) {
      milestone('csv_download_click', {page_location:location.origin + location.pathname});
    }
    if (event.target.id === 'report-export' && !event.target.disabled) milestone('report_export_click');
  });
})();
