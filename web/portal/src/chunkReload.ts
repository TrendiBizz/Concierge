/**
 * Recover from a hashed chunk that a deploy removed under an open tab.
 *
 * A tab loaded before a deploy asks for `assets/Knowledge-<oldhash>.js`; the server honestly
 * 404s it. Reloading picks up the new index and its new hashes. The guard must not be permanent:
 * a second deploy later in the same tab must recover too, while a genuinely missing chunk must
 * not reload forever. One reload per short window, shared by the Vite hook and the ErrorBoundary.
 */
const KEY = 'concierge.chunkReloadAt';
const WINDOW_MS = 15_000;

export function recoverFromStaleChunk(now = Date.now()): boolean {
  try {
    const last = Number(sessionStorage.getItem(KEY) || 0);
    if (Number.isFinite(last) && now - last < WINDOW_MS) return false;
    sessionStorage.setItem(KEY, String(now));
  } catch {
    return false;
  }
  // A plain reload can reuse the cached document; the changing query makes the shell a new URL.
  const url = new URL(window.location.href);
  url.searchParams.set('v', String(now));
  window.location.replace(url.toString());
  return true;
}

/** True when a rejected lazy import is the deploy-replaced-chunk case, not a real page error. */
export function isStaleChunkError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return /dynamically imported module|module script failed|ChunkLoadError|Importing a module script failed/i.test(message);
}
