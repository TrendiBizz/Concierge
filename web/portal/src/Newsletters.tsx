import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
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

type Block = {type: string; text: string; url: string};
type Stats = {sent: number; failed: number; waiting: number; unique_clicks: number; click_rate: number; soft_opens: number; open_rate_soft: number; links: {url: string; clicks: number}[]; click_tracking: boolean; note: string};
type Newsletter = {id: number; name: string; subject: string; status: string; recipient_count: number; stats?: Stats};
const LABEL: Record<string, string> = {heading: 'Heading', text: 'Paragraph', button: 'Button', image: 'Image', divider: 'Divider'};

/** Build an email from blocks, see who it reaches, send it, and see how many clicked. Only people who agreed to marketing emails are included. */
export function Newsletters({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Newsletter[]>([]);
  const [problems, setProblems] = useState<string[]>([]);
  const [name, setName] = useState('');
  const [subject, setSubject] = useState('');
  const [blocks, setBlocks] = useState<Block[]>([{type: 'heading', text: '', url: ''}, {type: 'text', text: '', url: ''}]);
  const [pv, setPv] = useState<{id: number; html: string; recipients: number} | null>(null);
  const [status, setStatus] = useState('');

  async function load() {
    try {
      const d = await api('/owner/newsletters') as {ready: string[]; newsletters: Newsletter[]};
      setItems(d.newsletters); setProblems(d.ready);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load newsletters'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  const set = (i: number, patch: Partial<Block>) => setBlocks(blocks.map((b, j) => (j === i ? {...b, ...patch} : b)));

  return (
    <Card>
      <Heading level={2}>Newsletters</Heading>
      <Text size="sm" color="secondary">
        Build an email from blocks, preview who gets it, and send. It only goes to people who agreed to marketing emails, never to anyone who unsubscribed, and every email has an unsubscribe link.
        Use {'{first}'} and {'{business}'} in the wording. You see how many people clicked each button. Opens are shown too, but treat them as a rough guide.
      </Text>
      {problems.length > 0 && <Text size="sm">Sending is not switched on yet: {problems.join(' ')}</Text>}
      <VStack gap={2}>
        <TextInput label="Name (for you)" value={name} onChange={setName} />
        <TextInput label="Subject line" value={subject} onChange={setSubject} />
        {blocks.map((b, i) => (
          <VStack key={i} gap={1}>
            <HStack gap={2}><Text size="sm"><b>{LABEL[b.type]}</b></Text><Button label="Remove" onClick={() => setBlocks(blocks.filter((_, j) => j !== i))} /></HStack>
            {b.type !== 'divider' && <TextArea label={b.type === 'button' ? 'Button label' : b.type === 'image' ? 'Describe the picture' : 'Text'} value={b.text} onChange={(x) => set(i, {text: x})} />}
            {(b.type === 'button' || b.type === 'image') && <TextInput label={b.type === 'button' ? 'Link (https://)' : 'Picture address (https://)'} value={b.url} onChange={(x) => set(i, {url: x})} />}
          </VStack>
        ))}
        <HStack gap={2} style={{flexWrap: 'wrap'}}>
          {Object.entries(LABEL).map(([t, l]) => <Button key={t} label={`Add ${l.toLowerCase()}`} onClick={() => setBlocks([...blocks, {type: t, text: '', url: ''}])} />)}
        </HStack>
        <Button label="Save and preview" variant="primary" onClick={() => void run(async () => {
          const r = await api('/owner/newsletters', 'POST', {name: name.trim(), subject: subject.trim(), blocks}) as {newsletter: Newsletter; preview: {recipients: number}};
          const p = await api(`/owner/newsletters/${r.newsletter.id}/preview`) as {html: string};
          setPv({id: r.newsletter.id, html: p.html, recipients: r.preview.recipients});
        }, 'Saved. Check the preview below, then send.')} />
      </VStack>
      {pv && (
        <VStack gap={2}>
          <Text size="sm">Preview. This would reach <b>{pv.recipients}</b> people.</Text>
          <iframe title="Newsletter preview" sandbox="" srcDoc={pv.html} style={{width: '100%', height: 420, border: '1px solid #ddd', borderRadius: 8, background: '#fff'}} />
          <Button label={`Send to ${pv.recipients} people`} variant="primary" onClick={() => {
            if (window.confirm(`Send this to ${pv.recipients} people now? It goes out gradually over the next hours.`)) {
              void run(async () => { await api(`/owner/newsletters/${pv.id}/send`, 'POST', {expected_recipients: pv.recipients}); setPv(null); }, 'Queued. It sends gradually.');
            }
          }} />
        </VStack>
      )}
      {items.map((n) => (
        <VStack key={n.id} gap={1}>
          <HStack gap={2}>
            <Text><b>{n.name}</b> — {n.status}, {n.recipient_count} people</Text>
            {n.status === 'queued' && <Button label="Cancel unsent" onClick={() => void run(() => api(`/owner/newsletters/${n.id}/cancel`, 'POST'), 'Cancelled.')} />}
          </HStack>
          {n.stats && n.status !== 'draft' && (
            <Text size="sm" color="secondary">
              Sent {n.stats.sent}, waiting {n.stats.waiting}, failed {n.stats.failed}. {n.stats.click_tracking ? `Clicked: ${n.stats.unique_clicks} people (${Math.round(n.stats.click_rate * 100)}%).` : 'Click tracking is not switched on.'} Opens (rough): {n.stats.soft_opens}.
              {n.stats.links.map((l) => ` ${l.url} ×${l.clicks}`).join(';')}
            </Text>
          )}
        </VStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
