/* Google Analytics 4 for trendibizz.com. Loaded as an external file because the CSP allows no inline script. */
window.dataLayer = window.dataLayer || [];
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
