/**
 * Studio moved from concierge.trendibizz.com to trendibizz.com/studio (2026-12-04, Jo).
 *
 * The sign-in lives in this browser's storage for one address, so a plain redirect would sign every
 * owner out, and a phone app installed from the old address would land on a sign-in box. On the old
 * address this swaps the stored session for a one-hour, single-use sign-in ticket (the same one the
 * install QR uses), then opens the new address with it in the fragment, where `#invite=` redeems it.
 * The session token itself never goes into a URL. Returns true while the page is leaving.
 */
export const OLD_HOST = 'concierge.trendibizz.com';
export const NEW_ORIGIN = 'https://trendibizz.com';

export function leaveOldHost(): boolean {
  if (location.hostname !== OLD_HOST) return false;
  const target = NEW_ORIGIN + location.pathname + location.search;
  let token = '';
  try { token = localStorage.getItem('concierge.token') || ''; } catch { /* storage blocked */ }
  // A link that already carries its own fragment (an invitation, a ticket) keeps it.
  if (!token || location.hash) {
    location.replace(target + location.hash);
    return true;
  }
  fetch('/owner/auth/install-ticket', {method: 'POST', headers: {Accept: 'application/json', Authorization: 'Bearer ' + token}})
    .then((response) => (response.ok ? response.json() : {}))
    .then((data: {url?: string}) => {
      const ticket = (String(data.url || '').match(/#k=([A-Za-z0-9_-]{20,100})$/) || [])[1] || '';
      location.replace(target + (ticket ? '#invite=' + ticket : ''));
    })
    .catch(() => location.replace(target));
  return true;
}
