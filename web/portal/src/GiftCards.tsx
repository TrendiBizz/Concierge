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

type GiftCard = {id: string; code: string; initial_cents: number; balance_cents: number; currency: string; recipient_name: string; recipient_email: string; status: string; expires_on: string | null};
const money = (c: number, cur: string) => `${(c / 100).toLocaleString(undefined, {minimumFractionDigits: 2})} ${cur}`;

/** Gift cards: a code with a balance. A record only; no money moves here. */
export function GiftCards({token}: {token: string}) {
  const api = useApi(token);
  const [cards, setCards] = useState<GiftCard[]>([]);
  const [amount, setAmount] = useState('50');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try { setCards((await api('/owner/gift-cards') as {cards: GiftCard[]}).cards); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load gift cards'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>Gift cards</Heading>
      <Text size="sm" color="secondary">Make a gift card with a code and a balance, email it to the person, and take money off it when they use it. This only keeps the record: it does not charge anyone, so take payment for the card yourself (for example with an invoice).</Text>
      <VStack gap={2}>
        <TextInput label="Amount" value={amount} onChange={setAmount} />
        <TextInput label="Recipient name (optional)" value={name} onChange={setName} />
        <TextInput label="Recipient email (optional, to email the card)" value={email} onChange={setEmail} />
        <Button label="Make gift card" variant="primary" onClick={() => void run(async () => {
          await api('/owner/gift-cards', 'POST', {amount_cents: Math.round(Number(amount) * 100), recipient_name: name.trim(), recipient_email: email.trim(), send_email: !!email.trim()});
          setName(''); setEmail('');
        }, 'Gift card made.' + (email.trim() ? ' Emailed to the recipient.' : ''))} />
      </VStack>
      {cards.map((c) => (
        <HStack key={c.id} gap={2} style={{flexWrap: 'wrap'}}>
          <Text>{c.code} — {money(c.balance_cents, c.currency)} left of {money(c.initial_cents, c.currency)}{c.recipient_name ? ` — ${c.recipient_name}` : ''}{c.status === 'void' ? ' (voided)' : ''}{c.expires_on ? ` — expires ${c.expires_on}` : ''}</Text>
          {c.status === 'active' && c.balance_cents > 0 && <Button label="Use" onClick={() => {
            const v = window.prompt('How much was used?');
            if (!v) return;
            const why = window.prompt('What for? (for example an invoice number)') || '';
            void run(() => api(`/owner/gift-cards/${c.id}/use`, 'POST', {amount_cents: Math.round(Number(v) * 100), reason: why}), 'Balance updated.');
          }} />}
          {c.status === 'active' && <Button label="Void" onClick={() => void run(() => api(`/owner/gift-cards/${c.id}/void`, 'POST'), 'Voided.')} />}
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
