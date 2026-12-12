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
import {Badge} from '@astryxdesign/core/Badge';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Job = {
  id: string; number: number; title: string; address: string; assignee: string; status: string; notes: string;
  scheduled_at: string | null; contact: {name?: string; email?: string; phone?: string}; photos: number;
  quotation_id: string | null; invoice_id: string | null; invoice_offer: boolean;
};
const NEXT: Record<string, Array<[string, string]>> = {
  scheduled: [['in_progress', 'Start job'], ['done', 'Mark done']],
  in_progress: [['done', 'Mark done'], ['scheduled', 'Back to scheduled']],
  done: [['in_progress', 'Reopen']],
  cancelled: [['scheduled', 'Reopen']],
};
const LABEL: Record<string, string> = {scheduled: 'Scheduled', in_progress: 'In progress', done: 'Done', cancelled: 'Cancelled'};

/** Work orders between a quote and its invoice. A job appears when a quote is accepted; finishing it offers the invoice. */
export function Jobs({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Job[]>([]);
  const [filter, setFilter] = useState('');
  const [title, setTitle] = useState('');
  const [address, setAddress] = useState('');
  const [crew, setCrew] = useState('');
  const [name, setName] = useState('');
  const [open, setOpen] = useState('');
  const [notes, setNotes] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api(`/owner/jobs${filter ? `?status=${filter}` : ''}`) as {jobs: Job[]}).jobs); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load jobs'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token, filter]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  async function addPhoto(job: Job, file: File | undefined) {
    if (!file) return;
    await run(async () => {
      const res = await fetch(`/owner/jobs/${job.id}/photos?caption=${encodeURIComponent(file.name.slice(0, 80))}`, {
        method: 'POST', headers: {Authorization: `Bearer ${token}`, 'Content-Type': file.type}, body: file,
      });
      if (!res.ok) throw new Error((await res.json().catch(() => ({detail: ''}))).detail || 'Photo not saved');
    }, 'Photo added.');
  }

  return (
    <Card>
      <Heading level={2}>Jobs</Heading>
      <Text size="sm" color="secondary">
        When a customer accepts a quote, its job appears here. Set the address and who is going, move it from scheduled to done, add photos, and when it is done you can send the invoice.
      </Text>
      <HStack gap={2} style={{flexWrap: 'wrap'}}>
        {['', 'scheduled', 'in_progress', 'done'].map((s) => (
          <Button key={s || 'all'} label={s ? LABEL[s] : 'All'} variant={filter === s ? 'primary' : 'secondary'} onClick={() => setFilter(s)} />
        ))}
      </HStack>
      <VStack gap={2}>
        <TextInput label="New job (no quote yet)" value={title} onChange={setTitle} />
        <TextInput label="Address" value={address} onChange={setAddress} />
        <TextInput label="Customer name" value={name} onChange={setName} />
        <TextInput label="Who is doing it" value={crew} onChange={setCrew} />
        <Button label="Add job" variant="primary" isDisabled={!title.trim()} onClick={() => void run(async () => {
          await api('/owner/jobs', 'POST', {title: title.trim(), address, assignee: crew, contact_name: name});
          setTitle(''); setAddress(''); setName(''); setCrew('');
        }, 'Job added.')} />
      </VStack>
      {items.length === 0 ? <Text>No jobs yet. They appear here when a customer accepts a quote.</Text> : null}
      {items.map((j) => (
        <VStack key={j.id} gap={1}>
          <HStack gap={2} style={{flexWrap: 'wrap'}}>
            <Text>#{j.number} {j.title}{j.contact?.name ? ` — ${j.contact.name}` : ''}{j.address ? ` — ${j.address}` : ''}{j.assignee ? ` — ${j.assignee}` : ''}</Text>
            <Badge label={LABEL[j.status] || j.status} variant={j.status === 'done' ? 'success' : j.status === 'in_progress' ? 'info' : 'warning'} />
            {(NEXT[j.status] || []).map(([to, label]) => (
              <Button key={to} label={label} onClick={() => void run(() => api(`/owner/jobs/${j.id}`, 'PATCH', {status: to}), `Job #${j.number}: ${LABEL[to]}.`)} />
            ))}
            {j.invoice_offer ? <Button label="Send invoice" variant="primary" onClick={() => void run(() => api(`/owner/jobs/${j.id}/invoice`, 'POST'), 'Invoice issued. Find it under Invoices.')} /> : null}
            <Button label={open === j.id ? 'Close' : 'Details'} onClick={() => { setOpen(open === j.id ? '' : j.id); setNotes(j.notes); }} />
          </HStack>
          {open === j.id ? (
            <VStack gap={2}>
              <TextArea label="Notes" value={notes} onChange={setNotes} />
              <Button label="Save notes" onClick={() => void run(() => api(`/owner/jobs/${j.id}`, 'PATCH', {notes}), 'Notes saved.')} />
              <Text>Photos: {j.photos}</Text>
              <input type="file" accept="image/jpeg,image/png,image/webp" aria-label={`Add a photo to job ${j.number}`} onChange={(e) => void addPhoto(j, e.target.files?.[0])} />
            </VStack>
          ) : null}
        </VStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
