import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {TextArea} from '@astryxdesign/core/TextArea';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Action = {type: string; text: string; subject?: string; delay_minutes: number};
type Workflow = {id: string; name: string; trigger: string; active: boolean; actions: Action[]};
const TYPES = ['sms', 'email', 'task', 'owner_alert'];
const TRADES = ['builder', 'plumber', 'electrician', 'roofer', 'painter', 'landscaper', 'cleaner', 'mechanic', 'beauty', 'other'];

/** "When X happens, after N minutes, do Y." Customer texts and emails only go to people who agreed to be contacted. */
export function Workflows({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Workflow[]>([]);
  const [name, setName] = useState('');
  const [trigger, setTrigger] = useState('lead_created');
  const [actions, setActions] = useState<Action[]>([]);
  const [type, setType] = useState('sms');
  const [text, setText] = useState('');
  const [delay, setDelay] = useState('0');
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api('/owner/workflows') as {workflows: Workflow[]}).workflows); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load workflows'); }
  }
  useEffect(() => { void load(); }, [token]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>Workflows</Heading>
      <Text size="sm" color="secondary">
        When something happens, do steps automatically. Use {'{first_name}'} and {'{business}'} in the text.
        Texts and emails only go to people who agreed to be contacted, and each step runs once per person.
      </Text>
      <VStack gap={1}>
        <Text size="sm" color="secondary">Quickest start: add ready-made follow-ups for your trade (a thank-you text to new enquiries, and a review request after a job). You can edit or delete them.</Text>
        <HStack gap={2} style={{flexWrap: 'wrap'}}>
          {TRADES.map((t) => <Button key={t} label={t} onClick={() => void run(async () => { await api(`/owner/workflow-templates/${t}`, 'POST'); }, 'Added the ready-made follow-ups below. Any you already had were left alone.')} />)}
        </HStack>
      </VStack>
      <VStack gap={2}>
        <TextInput label="Name" value={name} onChange={setName} />
        <TextInput label="When (lead_created or appointment_completed)" value={trigger} onChange={setTrigger} />
        <TextInput label="Step type (sms, email, task, owner_alert)" value={type} onChange={setType} />
        <TextArea label="Step text" value={text} onChange={setText} />
        <TextInput label="Wait this many minutes first" value={delay} onChange={setDelay} />
        <Button label="Add step" onClick={() => {
          if (!TYPES.includes(type.trim()) || !text.trim() || actions.length >= 5) { setStatus('Pick a step type, add text (max 5 steps).'); return; }
          setActions([...actions, {type: type.trim(), text, delay_minutes: Number(delay) || 0}]); setText('');
        }} />
        {actions.map((a, i) => <Text key={i} size="sm">{i + 1}. after {a.delay_minutes} min: {a.type} — {a.text}</Text>)}
        <Button label="Save workflow" variant="primary" onClick={() => {
          if (!name.trim() || !actions.length) { setStatus('Needs a name and at least one step.'); return; }
          void run(async () => { await api('/owner/workflows', 'POST', {name: name.trim(), trigger: trigger.trim(), actions}); setName(''); setActions([]); }, 'Saved. It runs from now on, not on past leads.');
        }} />
      </VStack>
      {items.map((w) => (
        <HStack key={w.id} gap={2}>
          <Text>{w.name} — when {w.trigger}, {w.actions.length} step(s){w.active ? '' : ' (off)'}</Text>
          <Button label={w.active ? 'Turn off' : 'Turn on'} onClick={() => void run(() => api(`/owner/workflows/${w.id}/active?active=${!w.active}`, 'PUT'), 'Updated.')} />
          <Button label="Delete" onClick={() => void run(() => api(`/owner/workflows/${w.id}`, 'DELETE'), 'Deleted.')} />
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
