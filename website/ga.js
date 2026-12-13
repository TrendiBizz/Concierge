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
