import { inspectReleaseExposure } from 'bla-agents';

export function checkRelease(directory) {
  const report = inspectReleaseExposure(directory);
  const { status, filesInspected, findings, limitations } = report;
  if (status !== 'complete' || !filesInspected || findings.length || limitations.length) {
    // Keep source text and map URLs out of CI logs.
    throw new Error(JSON.stringify({ directory, status, filesInspected, findings, limitations }));
  }
  return filesInspected;
}
