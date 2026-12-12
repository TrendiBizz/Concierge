import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Msg = {id: string; status: string; reason: string; template: string; name: string; send_at: string};
type Lead = {id: string; name?: string; phone?: string; consent_whatsapp?: boolean};
type Template = {name: string; language: string; category: string};

/** Start a WhatsApp conversation with an approved message template, only with people who agreed to WhatsApp messages. */
export function WhatsApp({token}: {token: string}) {
  const api = useApi(token);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [connected, setConnected] = useState(false);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [note, setNote] = useState('');
  const [tpl, setTpl] = useState('');
  const [vars, setVars] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try {
      const d = await api('/owner/whatsapp') as {connected: boolean; messages: Msg[]};
      setMsgs(d.messages); setConnected(d.connected);
      setLeads((((await api('/owner/crm')) as {leads?: Lead[]}).leads || []).filter((l) => l.phone).slice(0, 30));
      const t = await api('/owner/meta-messaging/whatsapp/templates') as {templates: Template[]; note?: string};
      setTemplates(t.templates); setNote(t.note || '');
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load WhatsApp'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>WhatsApp messages</Heading>
      <Text size="sm" color="secondary">
        WhatsApp only lets a business start a conversation with a message template Meta has approved, and only with people who agreed to WhatsApp messages.
        Record where they agreed, pick a template, and we send it between 8am and 9pm their time. A reply of STOP turns it off for that person straight away.
        {connected ? '' : ' Connect your WhatsApp Business number first (Integrations); until then messages wait in the queue.'} Meta may charge your WhatsApp Business account for conversations; we charge nothing extra.
      </Text>
      {note && <Text size="sm">{note}</Text>}
      <VStack gap={2}>
        <Text size="sm">Approved templates: {templates.length ? templates.map((t) => t.name).join(', ') : 'none loaded'}</Text>
        <TextInput label="Template name" value={tpl} onChange={setTpl} />
        <TextInput label="Fill-ins, separated by | (for example Ann|Tuesday)" value={vars} onChange={setVars} />
      </VStack>
      {leads.map((l) => (
        <HStack key={l.id} gap={2} style={{flexWrap: 'wrap'}}>
          <Text>{l.name || l.phone} {l.phone}{l.consent_whatsapp ? ' ✓ agreed' : ''}</Text>
          {!l.consent_whatsapp && <Button label="They agreed" onClick={() => {
            const basis = window.prompt('Where did they agree to WhatsApp messages? (for example: ticked the box on our web form)') || '';
            if (basis) void run(() => api(`/owner/whatsapp/consent/${l.id}`, 'PUT', {consent: true, basis}), 'Recorded.');
          }} />}
          {l.consent_whatsapp && <Button label="Send template" onClick={() => void run(() => api('/owner/whatsapp/send', 'POST', {lead_id: l.id, template_name: tpl.trim(), variables: vars.split('|').map((v) => v.trim()).filter(Boolean)}), 'Queued. It sends in the allowed hours.')} />}
        </HStack>
      ))}
      {msgs.map((m) => (
        <HStack key={m.id} gap={2}>
          <Text size="sm">{m.name || 'Contact'} — {m.template} — {m.status}{m.reason ? ` (${m.reason})` : ''} — {m.send_at.slice(0, 16).replace('T', ' ')}</Text>
          {m.status === 'queued' && <Button label="Cancel" onClick={() => void run(() => api(`/owner/whatsapp/${m.id}/cancel`, 'POST'), 'Cancelled.')} />}
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
