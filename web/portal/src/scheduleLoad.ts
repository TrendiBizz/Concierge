// Start network work after the commit. A superseded effect (including the
// StrictMode probe) must not issue a second request or clear the new view.
export function scheduleLoad(start: () => void) {
  let current = true;
  queueMicrotask(() => { if (current) start(); });
  return () => { current = false; };
}
