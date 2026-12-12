import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {TextArea} from '@astryxdesign/core/TextArea';
import {Badge} from '@astryxdesign/core/Badge';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Routine = {
  id: string; name: string; enabled: boolean; trigger: Record<string, unknown>; action: Record<string, unknown>;
  quiet: Record<string, string>; next_run_at: string | null; last_run_at: string | null;
  last_result: string; last_error: string;
};
const FREQ = ['weekly', 'monthly', 'interval'] as const;
const DAY_LABEL = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function when(r: Routine) {
  const t = r.trigger as {type?: string; time?: string; days?: number[]; minutes?: number; day?: number; at?: string};
  if (t.type === 'weekly') return `Every ${(t.days || []).map((d) => DAY_LABEL[d - 1]).join(', ') || 'day'} at ${t.time}`;
  if (t.type === 'monthly') return `Day ${t.day || 1} at ${t.time}`;
  if (t.type === 'interval') return `Every ${t.minutes || 30} min, ${(t as {start?: string}).start || '08:00'}–${(t as {end?: string}).end || '17:00'}`;
  if (t.type === 'once') return `Once at ${t.at}`;
  return String(t.type || '');
}

/** Time-based owner routines: a trigger in the business timezone and one safe action. */
export function Routines({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Routine[]>([]);
  const [name, setName] = useState('');
  const [freq, setFreq] = useState<(typeof FREQ)[number]>('weekly');
  const [time, setTime] = useState('08:00');
  const [days, setDays] = useState('1,2,3,4,5');
  const [monthDay, setMonthDay] = useState('1');
  const [minutes, setMinutes] = useState('30');
  const [windowStart, setWindowStart] = useState('08:00');
  const [windowEnd, setWindowEnd] = useState('17:00');
  const [kind, setKind] = useState<'task' | 'agent_run'>('task');
  const [title, setTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [quietStart, setQuietStart] = useState('');
  const [quietEnd, setQuietEnd] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api('/owner/routines') as {routines: Routine[]}).routines); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load routines'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

  function trigger() {
    if (freq === 'weekly') return {type: 'weekly', time, days: days.split(/[^\d]+/).map(Number).filter((d) => d >= 1 && d <= 7)};
    if (freq === 'monthly') return {type: 'monthly', time, day: Number(monthDay) || 1};
    return {type: 'interval', minutes: Number(minutes) || 30, start: '08:00', end: '17:00', days: [1,2,3,4,5]};
  }
  async function add() {
    if (!name.trim() || !title.trim()) return;
    setStatus('');
    try {
      await api('/owner/routines', 'POST', {
        name: name.trim(), trigger: trigger(),
        action: kind === 'task' ? {type: 'task', title: title.trim(), notes} : {type: 'agent_run', task: title.trim(), profile: 'general'},
        quiet: quietStart && quietEnd ? {start: quietStart, end: quietEnd} : {},
      });
      setName(''); setTitle(''); setNotes(''); setStatus('Routine saved.'); await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save the routine'); }
  }
  async function toggle(r: Routine) {
    try { await api(`/owner/routines/${r.id}`, 'PATCH', {enabled: !r.enabled}); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not change the routine'); }
  }
  async function remove(r: Routine) {
    try { await api(`/owner/routines/${r.id}`, 'DELETE'); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not delete the routine'); }
  }

  return (
    <Card>
      <Heading level={2}>Routines</Heading>
      <Text size="sm" color="secondary">
        Things Concierge does on a schedule in your business timezone. A routine either adds a to-do or starts one bounded AI run. Quiet hours defer it to the end of the window.
      </Text>
      {status ? <StatusLine tone="info" text={status} /> : null}
      <VStack gap={2}>
        <TextInput label="Routine name" value={name} onChange={setName} />
        <HStack gap={2} style={{flexWrap: 'wrap'}}>
          {FREQ.map((f) => <Button key={f} label={f[0].toUpperCase() + f.slice(1)} variant={freq === f ? 'primary' : 'secondary'} onClick={() => setFreq(f)} />)}
        </HStack>
        {freq === 'interval' ? (
          <HStack gap={2}>
            <TextInput label="Window start (HH:MM)" value={windowStart} onChange={setWindowStart} />
            <TextInput label="Window end (HH:MM)" value={windowEnd} onChange={setWindowEnd} />
          </HStack>
        ) : <TextInput label="Time (HH:MM)" value={time} onChange={setTime} />}
        {freq === 'weekly' ? <TextInput label="Days (1=Mon … 7=Sun)" value={days} onChange={setDays} /> : null}
        {freq === 'monthly' ? <TextInput label="Day of month" value={monthDay} onChange={setMonthDay} /> : null}
        {freq === 'interval' ? <TextInput label="Every N minutes (working hours)" value={minutes} onChange={setMinutes} /> : null}
        <HStack gap={2}>
          <Button label="Add a to-do" variant={kind === 'task' ? 'primary' : 'secondary'} onClick={() => setKind('task')} />
          <Button label="Start an AI run" variant={kind === 'agent_run' ? 'primary' : 'secondary'} onClick={() => setKind('agent_run')} />
        </HStack>
        <TextInput label={kind === 'task' ? 'To-do title' : 'What should the run do?'} value={title} onChange={setTitle} />
        {kind === 'task' ? <TextArea label="Notes (optional)" value={notes} onChange={setNotes} /> : null}
        <HStack gap={2}>
          <TextInput label="Quiet from (optional)" value={quietStart} onChange={setQuietStart} />
          <TextInput label="Quiet to (optional)" value={quietEnd} onChange={setQuietEnd} />
        </HStack>
        <Button label="Save routine" variant="primary" isDisabled={!name.trim() || !title.trim()} onClick={() => void add()} />
      </VStack>

      <Heading level={3}>Your routines</Heading>
      {items.length === 0 ? <Text>No routines yet.</Text> : null}
      <VStack gap={2}>
        {items.map((r) => (
          <div key={r.id} style={{borderTop: '1px solid var(--border, #d9e2ed)', paddingTop: 12}}>
            <HStack gap={2} style={{justifyContent: 'space-between', flexWrap: 'wrap'}}>
              <HStack gap={2} style={{flexWrap: 'wrap'}}>
                <Badge label={r.enabled ? 'On' : 'Off'} variant={r.enabled ? 'success' : 'warning'} />
                <Text weight="semibold">{r.name}</Text>
                <Text size="sm" color="secondary">{when(r)}{r.next_run_at ? ` · next ${new Date(r.next_run_at).toLocaleString()}` : ''}</Text>
              </HStack>
              <HStack gap={2}>
                <Button label={r.enabled ? 'Turn off' : 'Turn on'} variant="secondary" onClick={() => void toggle(r)} />
                <Button label="Delete" variant="secondary" onClick={() => void remove(r)} />
              </HStack>
            </HStack>
            {r.last_result ? <Text size="sm" color="secondary">Last: {r.last_result}</Text> : null}
            {r.last_error ? <Text size="sm" color="secondary">Failed: {r.last_error}</Text> : null}
          </div>
        ))}
      </VStack>
    </Card>
  );
}
