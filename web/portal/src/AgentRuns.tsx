import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {TextArea} from '@astryxdesign/core/TextArea';
import {Badge} from '@astryxdesign/core/Badge';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Profile = {name: string; title: string; description: string; tools: string[]; minutes: number; rounds: number};
type Run = {
  id: string; profile: string; title: string; status: string; result: string; error: string;
  rounds: number; budget_rounds: number; created_at: string;
  steps?: Array<{seq: number; kind: string; summary: string}>;
  findings?: Array<{claim: string; url: string; quote: string; verified: boolean}>;
};
type Change = {id: string; label: string; kind: string; created_at: string; undone_at: string | null};
const LIVE = new Set(['queued', 'running']);
const LABEL: Record<string, string> = {queued: 'Queued', running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Cancelled'};

/** Bounded AI work with a role, a budget and a visible checklist. Nothing sends or charges by itself. */
export function AgentRuns({token}: {token: string}) {
  const api = useApi(token);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [profile, setProfile] = useState('general');
  const [task, setTask] = useState('');
  const [open, setOpen] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [changes, setChanges] = useState<Change[]>([]);

  async function load() {
    try {
      const [p, r, u] = await Promise.all([
        api('/owner/agent-runs/profiles') as Promise<{profiles: Profile[]}>,
        api('/owner/agent-runs') as Promise<{runs: Run[]}>,
        api('/owner/undo') as Promise<{entries: Change[]}>,
      ]);
      setProfiles(p.profiles);
      setRuns(r.runs);
      setChanges(u.entries);
      if (open) {
        const one = await api(`/owner/agent-runs/${open}`) as Run;
        setRuns((cur) => cur.map((x) => x.id === one.id ? one : x));
      }
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load agent runs'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  const onLoadEffect2 = useEffectEvent(() => {
    if (!runs.some((r) => LIVE.has(r.status))) return;
    const t = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(t);
  });
  useEffect(() => onLoadEffect2(), [runs, token, open]);

  async function start() {
    if (!task.trim() || busy) return;
    setBusy(true);
    try {
      await api('/owner/agent-runs', 'POST', {task: task.trim(), profile});
      setTask(''); setStatus('Run queued. It works in the background.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not start the run'); }
    finally { setBusy(false); }
  }
  async function cancel(id: string) {
    try { await api(`/owner/agent-runs/${id}/cancel`, 'POST'); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not cancel'); }
  }
  async function undoChange(id: string) {
    try { await api(`/owner/undo/${id}`, 'POST'); setStatus('Change undone.'); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not undo that change'); }
  }
  async function show(id: string) {
    if (open === id) { setOpen(''); return; }
    try { const one = await api(`/owner/agent-runs/${id}`) as Run; setOpen(id); setRuns((cur) => cur.map((x) => x.id === one.id ? one : x)); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load the run'); }
  }

  const chosen = profiles.find((p) => p.name === profile);
  return (
    <Card>
      <Heading level={2}>AI runs</Heading>
      <Text size="sm" color="secondary">
        Give Concierge one bounded job. It works in the background, saves a checkpoint after every step, and stops at its time and step budget. It cannot send messages, charge cards or delete anything.
      </Text>
      {status ? <StatusLine tone="info" text={status} /> : null}
      <VStack gap={2}>
        <HStack gap={2} style={{flexWrap: 'wrap'}}>
          {profiles.map((p) => (
            <Button key={p.name} label={p.title} variant={profile === p.name ? 'primary' : 'secondary'} onClick={() => setProfile(p.name)} />
          ))}
        </HStack>
        {chosen ? <Text size="sm" color="secondary">{chosen.description} · about {chosen.minutes} min · {chosen.rounds} steps · tools: {chosen.tools.join(', ')}</Text> : null}
        <TextArea label="What should it do?" value={task} onChange={setTask} />
        <Button label={busy ? 'Starting…' : 'Start run'} variant="primary" isDisabled={!task.trim() || busy} onClick={() => void start()} />
      </VStack>

      <Heading level={3}>Recent runs</Heading>
      {runs.length === 0 ? <Text>No runs yet.</Text> : null}
      <VStack gap={2}>
        {runs.map((r) => (
          <div key={r.id} style={{borderTop: '1px solid var(--border, #d9e2ed)', paddingTop: 12}}>
            <HStack gap={2} style={{justifyContent: 'space-between', flexWrap: 'wrap'}}>
              <HStack gap={2} style={{flexWrap: 'wrap'}}>
                <Badge label={LABEL[r.status] || r.status} variant={r.status === 'failed' ? 'error' : r.status === 'done' ? 'success' : r.status === 'running' ? 'info' : 'warning'} />
                <Text weight="semibold">{r.title}</Text>
                <Text size="sm" color="secondary">{r.profile} · {r.rounds}/{r.budget_rounds} steps</Text>
              </HStack>
              <HStack gap={2}>
                <Button label={open === r.id ? 'Hide' : 'Details'} variant="secondary" onClick={() => void show(r.id)} />
                {LIVE.has(r.status) ? <Button label="Stop" variant="secondary" onClick={() => void cancel(r.id)} /> : null}
              </HStack>
            </HStack>
            {r.error ? <Text size="sm" color="secondary">{r.error}</Text> : null}
            {open === r.id ? (
              <VStack gap={1}>
                {r.steps?.length ? r.steps.map((s) => (
                  <Text key={s.seq} size="sm" color="secondary">{s.seq}. {s.kind}: {s.summary}</Text>
                )) : <Text size="sm" color="secondary">No steps yet.</Text>}
                {r.findings?.length ? (
                  <VStack gap={1}>
                    <Text weight="semibold">Verified sources</Text>
                    {r.findings.map((f, i) => <Text key={`${f.url}-${i}`} size="sm" color="secondary">{f.url} — {f.claim}</Text>)}
                  </VStack>
                ) : null}
                {r.result ? <Text style={{whiteSpace: 'pre-wrap'}}>{r.result}</Text> : null}
              </VStack>
            ) : r.result ? <Text size="sm" color="secondary">{r.result.slice(0, 240)}{r.result.length > 240 ? '…' : ''}</Text> : null}
          </div>
        ))}
      </VStack>

      <Heading level={3}>Recent reversible changes</Heading>
      <Text size="sm" color="secondary">Job, enquiry and AI-created to-do changes that support undo. Concierge checks the record has not changed again before it restores it.</Text>
      {changes.length === 0 ? <Text size="sm" color="secondary">No AI changes recorded yet.</Text> : null}
      <VStack gap={2}>
        {changes.map((c) => (
          <HStack key={c.id} gap={2} style={{justifyContent: 'space-between', flexWrap: 'wrap'}}>
            <Text size="sm">{c.label}{c.undone_at ? ' · undone' : ''}</Text>
            {!c.undone_at ? <Button label="Undo" variant="secondary" onClick={() => void undoChange(c.id)} /> : null}
          </HStack>
        ))}
      </VStack>
    </Card>
  );
}
