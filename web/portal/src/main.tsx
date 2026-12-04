import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import {ErrorBoundary} from './ErrorBoundary.tsx'
import {initInstallCapture} from './installPrompt'
import {leaveOldHost} from './moveHost'
import {recoverFromStaleChunk} from './chunkReload'

// A deploy replaces the hashed chunk files. A window opened before it will ask for a chunk that
// no longer exists; Vite reports that here, and the shared guard reloads once onto the new build.
// It must be able to recover again after a later deploy (reported 2026-12-04 on the Knowledge tab).
// Capture the browser's install offer before React mounts: it fires early and only once.
initInstallCapture()

window.addEventListener('vite:preloadError', (event) => {
  if (recoverFromStaleChunk()) event.preventDefault()
})

if (!leaveOldHost()) createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)
