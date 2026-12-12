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

type Rec = {id: string; name: string; script: string; audio_url: string};
type Drop = {id: string; status: string; reason: string; name: string; scheduled_for: string};
type Lead = {id: string; name?: string; phone?: string; consent_contact?: boolean};

/** Leave a pre-recorded message on a voicemail. Only to people who agreed to be contacted; never played to someone who answers. */
export function VoicemailDrops({token}: {token: string}) {
  const api = useApi(token);
  const [recs, setRecs] = useState<Rec[]>([]);
  const [drops, setDrops] = useState<Drop[]>([]);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [rec, setRec] = useState('');
  const [name, setName] = useState('');
  const [script, setScript] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try {
      setRecs((await api('/owner/voicemail-drops/recordings') as {recordings: Rec[]}).recordings);
      const d = await api('/owner/voicemail-drops') as {drops: Drop[]; delivery_enabled: boolean};
      setDrops(d.drops); setEnabled(d.delivery_enabled);
      setLeads((((await api('/owner/crm')) as {leads?: Lead[]}).leads || []).filter((l) => l.consent_contact && l.phone).slice(0, 30));
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load voicemail drops'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>Voicemail drops</Heading>
      <Text size="sm" color="secondary">
        Leave a short recorded message on someone&apos;s voicemail. It only goes to people who agreed to be contacted, never to anyone who opted out, at most once a week per number,
        between 9am and 7pm their time, and it is never played to a person who answers. We add your business name and how to opt out to every spoken message.
        {enabled ? '' : ' Calling is switched off for now, so drops are queued and wait until it is turned on.'} Check your local calling rules; this is a tool, not legal advice.
      </Text>
      <VStack gap={2}>
        <TextInput label="Recording name" value={name} onChange={setName} />
        <TextArea label="What should it say? (max 500 characters)" value={script} onChange={setScript} />
        <Button label="Save recording" variant="primary" onClick={() => void run(async () => { await api('/owner/voicemail-drops/recordings', 'POST', {name: name.trim(), script}); setName(''); setScript(''); }, 'Recording saved.')} />
      </VStack>
      {recs.map((r) => (
        <HStack key={r.id} gap={2}>
          <Button label={r.name} variant={r.id === rec ? 'primary' : undefined} onClick={() => setRec(r.id)} />
          <Text size="sm">{r.script || r.audio_url}</Text>
          <Button label="Delete" onClick={() => void run(() => api(`/owner/voicemail-drops/recordings/${r.id}`, 'DELETE'), 'Deleted.')} />
        </HStack>
      ))}
      <Text size="sm">{rec ? 'Pick who gets it (people who agreed to be contacted):' : 'Pick a recording above first.'}</Text>
      {rec && leads.map((l) => (
        <HStack key={l.id} gap={2}>
          <Text>{l.name || l.phone} {l.phone}</Text>
          <Button label="Queue voicemail" onClick={() => void run(() => api('/owner/voicemail-drops', 'POST', {lead_id: l.id, recording_id: rec}), 'Queued. It goes out in calling hours once calling is on.')} />
        </HStack>
      ))}
      {drops.map((d) => (
        <HStack key={d.id} gap={2}>
          <Text size="sm">{d.name || 'Contact'} — {d.status}{d.reason ? ` (${d.reason})` : ''} — {d.scheduled_for.slice(0, 16).replace('T', ' ')}</Text>
          {d.status === 'queued' && <Button label="Cancel" onClick={() => void run(() => api(`/owner/voicemail-drops/${d.id}/cancel`, 'POST'), 'Cancelled.')} />}
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
