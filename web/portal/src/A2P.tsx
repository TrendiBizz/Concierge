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

type Data = Record<string, string | string[]> & {sample_messages: string[]};
type View = {status: string; data: Data; checks: {key: string; ok: boolean; message: string}[]; ready: boolean; needed: boolean; note: string;
  provider_ref: string; rejection_reason: string; suggestion: {use_case: string; campaign_description: string; sample_messages: string[]; opt_in_description: string}};
const TEXT_FIELDS: [string, string][] = [
  ['legal_name', 'Legal business name'], ['business_type', 'Business type (sole_proprietor, llc, corporation, partnership, nonprofit)'], ['tax_id', 'US EIN (12-3456789; blank for sole proprietor)'],
  ['website', 'Website (https://)'], ['address', 'Business address'], ['contact_name', 'Contact name'], ['contact_email', 'Contact email'], ['contact_phone', 'Contact phone'],
  ['use_case', 'What the texts are for (customer_care, account_notification, low_volume_mixed, marketing)'], ['opt_in_url', 'Page where people agree to texts (https://)'],
  ['privacy_url', 'Privacy policy link (https://)'], ['terms_url', 'Terms link (https://)'],
];

/** US text-message registration (A2P 10DLC): we collect and check the answers carriers reject on, and make a paste-ready packet. Nothing is submitted or paid from here. */
export function A2P({token}: {token: string}) {
  const api = useApi(token);
  const [v, setV] = useState<View | null>(null);
  const [d, setD] = useState<Data | null>(null);
  const [status, setStatus] = useState('');
  const [packet, setPacket] = useState('');

  async function load() {
    try { const r = await api('/owner/a2p') as View; setV(r); setD(r.data); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  if (!v || !d) return <Card><Text>Loading…</Text><StatusLine text={status} /></Card>;
  const set = (k: string, val: string) => setD({...d, [k]: val});

  return (
    <Card>
      <Heading level={2}>US text registration</Heading>
      <Text size="sm" color="secondary">{v.note} Fill this in, fix anything on the checklist, then copy the packet into your SMS provider&apos;s forms. We do not submit it or pay anything for you. Status: <b>{v.status}</b>{v.provider_ref ? ` (ref ${v.provider_ref})` : ''}.</Text>
      {v.rejection_reason && <Text size="sm">Last rejection: {v.rejection_reason}</Text>}
      <VStack gap={2}>
        {TEXT_FIELDS.map(([k, label]) => <TextInput key={k} label={label} value={String(d[k] || '')} onChange={(x) => set(k, x)} />)}
        <TextArea label="Who you text and why" value={String(d.campaign_description || '')} onChange={(x) => set('campaign_description', x)} />
        <TextArea label="Sample messages (one per line, 2 to 5; name your business and say Reply STOP to opt out)" value={(d.sample_messages || []).join('\n')} onChange={(x) => setD({...d, sample_messages: x.split('\n')})} />
        <TextArea label="How people agree to get texts" value={String(d.opt_in_description || '')} onChange={(x) => set('opt_in_description', x)} />
        <HStack gap={2}>
          <Button label="Fill the wording for me" onClick={() => setD({...d, use_case: v.suggestion.use_case, campaign_description: v.suggestion.campaign_description, sample_messages: v.suggestion.sample_messages, opt_in_description: v.suggestion.opt_in_description})} />
          <Button label="Save" variant="primary" onClick={() => void run(() => api('/owner/a2p', 'PUT', d), 'Saved.')} />
        </HStack>
      </VStack>
      {v.checks.map((c) => <Text key={c.key} size="sm">{c.ok ? '✓' : '✗'} {c.message}</Text>)}
      {v.ready && v.status === 'ready' && (
        <HStack gap={2}>
          <Button label="Show packet" onClick={() => void run(async () => { setPacket((await api('/owner/a2p/packet') as {packet: string}).packet); }, 'Packet ready to copy.')} />
          <Button label="I submitted it" onClick={() => void run(() => api('/owner/a2p/submitted', 'POST', {provider_ref: window.prompt('Reference number from the provider (optional)') || ''}), 'Marked as submitted.')} />
        </HStack>
      )}
      {packet && <TextArea label="Packet (copy this)" value={packet} onChange={() => undefined} />}
      {v.status === 'submitted' && (
        <HStack gap={2}>
          <Button label="It was approved" onClick={() => void run(() => api('/owner/a2p/result', 'POST', {approved: true}), 'Marked approved.')} />
          <Button label="It was rejected" onClick={() => { const reason = window.prompt('Why was it rejected?') || ''; if (reason) void run(() => api('/owner/a2p/result', 'POST', {approved: false, reason}), 'Marked rejected. You can edit and try again.'); }} />
        </HStack>
      )}
      <StatusLine text={status} />
    </Card>
  );
}
