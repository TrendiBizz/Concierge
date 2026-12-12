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

type Contract = {id: string; title: string; status: string; signer_name: string; signer_email: string; link: string; signed_at: string | null};
const SAMPLE = '{business} agrees to provide the services described below to {signer_name}.\n\nServices and price:\n\nPayment terms:\n\nBy signing, both parties agree to these terms. Dated {date}.';

/** Write an agreement, send the signer a link, and see when they have signed. Typed-name signatures; not for documents the law needs on paper or witnessed. */
export function Contracts({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Contract[]>([]);
  const [title, setTitle] = useState('');
  const [signer, setSigner] = useState('');
  const [email, setEmail] = useState('');
  const [body, setBody] = useState(SAMPLE);
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api('/owner/contracts') as {contracts: Contract[]}).contracts); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load contracts'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>Contracts</Heading>
      <Text size="sm" color="secondary">
        Write an agreement, email the signer a link, and they sign by typing their name. We keep the time, their device details and a fingerprint of the exact text.
        Once sent, the text is locked. Not suitable for documents the law requires on paper or witnessed (check with your lawyer). This is a tool, not legal advice.
      </Text>
      <VStack gap={2}>
        <TextInput label="Title" value={title} onChange={setTitle} />
        <TextInput label="Signer's full name" value={signer} onChange={setSigner} />
        <TextInput label="Signer's email" value={email} onChange={setEmail} />
        <TextArea label="Agreement text (use {business}, {signer_name}, {date})" value={body} onChange={setBody} />
        <Button label="Save draft" variant="primary" onClick={() => void run(async () => {
          await api('/owner/contracts', 'POST', {title: title.trim(), signer_name: signer.trim(), signer_email: email.trim(), body});
          setTitle(''); setSigner(''); setEmail('');
        }, 'Draft saved. Send it from the list below.')} />
      </VStack>
      {items.map((c) => (
        <HStack key={c.id} gap={2} style={{flexWrap: 'wrap'}}>
          <Text>{c.title} — {c.signer_name} — {c.status}{c.signed_at ? ` ${c.signed_at.slice(0, 10)}` : ''}</Text>
          {(c.status === 'draft' || c.status === 'sent') && <Button label={c.status === 'draft' ? 'Email to signer' : 'Resend'} onClick={() => void run(() => api(`/owner/contracts/${c.id}/send`, 'POST'), 'Sent to the signer.')} />}
          {c.status !== 'draft' && <Button label="Copy link" onClick={() => void run(async () => { await navigator.clipboard.writeText(c.link); }, 'Link copied.')} />}
          {c.status !== 'signed' && c.status !== 'void' && <Button label="Void" onClick={() => void run(() => api(`/owner/contracts/${c.id}/void`, 'POST'), 'Voided.')} />}
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
