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

type Client = {id: string; name: string; slug: string; leads_30d: number; open_value_cents: number; unanswered: number; booked_7d: number; paid_30d_cents: number};
type Overview = {agency: {name: string; brand: {brand_name: string; logo_url: string; accent: string; custom_domain: string}}; role: string; clients: Client[]; totals: Record<string, number>};
const money = (c: number) => '$' + Math.round(c / 100).toLocaleString();

/** Agency mode: one login, many client businesses. Dashboard, switcher, white-label brand. */
export function Agency({token}: {token: string}) {
  const api = useApi(token);
  const [ov, setOv] = useState<Overview | null>(null);
  const [none, setNone] = useState(false);
  const [name, setName] = useState('');
  const [client, setClient] = useState('');
  const [brand, setBrand] = useState({brand_name: '', logo_url: '', accent: '', custom_domain: ''});
  const [status, setStatus] = useState('');

  async function load() {
    try {
      const d = await api('/owner/agency') as Overview;
      setOv(d); setNone(false); setBrand(d.agency.brand);
    } catch (e) {
      const m = e instanceof Error ? e.message : '';
      if (/no agency/i.test(m)) setNone(true); else setStatus(m || 'Could not load the agency');
    }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  async function enter(c: Client) {
    try { await api(`/owner/agency/switch/${c.id}`, 'POST', {}); window.location.reload(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not open that client'); }
  }

  if (none) {
    return (
      <Card>
        <Heading level={2}>Agency mode</Heading>
        <Text size="sm" color="secondary">Manage several client businesses from this one login: a dashboard of all of them, a switcher, and your own brand on their Studio. Your own business stays separate.</Text>
        <TextInput label="Agency name" value={name} onChange={setName} />
        <Button label="Turn this business into an agency" variant="primary" isDisabled={name.trim().length < 2} onClick={() => void run(() => api('/owner/agency', 'POST', {name: name.trim()}), 'Agency created.')} />
        <StatusLine text={status} />
      </Card>
    );
  }
  if (!ov) return <Card><Text>Loading…</Text><StatusLine text={status} /></Card>;
  const isOwner = ov.role === 'owner';
  return (
    <Card>
      <Heading level={2}>{ov.agency.name}: all clients</Heading>
      <Text size="sm" color="secondary">
        {ov.clients.length} client(s): {ov.totals.leads_30d} enquiries in 30 days, {money(ov.totals.open_value_cents)} open pipeline, {ov.totals.unanswered} unanswered messages, {ov.totals.booked_7d} booked this week, {money(ov.totals.paid_30d_cents)} paid in 30 days.
      </Text>
      {ov.clients.map((c) => (
        <HStack key={c.id} gap={2} style={{flexWrap: 'wrap', alignItems: 'center'}}>
          <Text><strong>{c.name}</strong>: {c.leads_30d} enquiries, {money(c.open_value_cents)} open, {c.unanswered} unanswered, {c.booked_7d} booked, {money(c.paid_30d_cents)} paid</Text>
          {ov.role !== 'viewer' ? <Button label={`Open ${c.name}`} variant="primary" onClick={() => void enter(c)} /> : null}
          {isOwner ? <Button label="Remove" onClick={() => { if (window.confirm(`Stop managing ${c.name}? Their business and data stay theirs; your access ends now.`)) void run(() => api(`/owner/agency/clients/${c.id}`, 'DELETE'), 'Client removed.'); }} /> : null}
        </HStack>
      ))}
      {isOwner ? (
        <VStack gap={2}>
          <Heading level={3}>Add a client business</Heading>
          <TextInput label="Business name" value={client} onChange={setClient} />
          <Button label="Add client" isDisabled={client.trim().length < 2} onClick={() => void run(async () => { await api('/owner/agency/clients', 'POST', {name: client.trim()}); setClient(''); }, 'Client added.')} />
          <Heading level={3}>Your brand on client Studios</Heading>
          <TextInput label="Brand name" value={brand.brand_name} onChange={(v) => setBrand({...brand, brand_name: v})} />
          <TextInput label="Logo address (https://…)" value={brand.logo_url} onChange={(v) => setBrand({...brand, logo_url: v})} />
          <TextInput label="Colour (e.g. #7c5cff)" value={brand.accent} onChange={(v) => setBrand({...brand, accent: v})} />
          <TextInput label="Custom domain (saved only; pointing it needs DNS and a certificate)" value={brand.custom_domain} onChange={(v) => setBrand({...brand, custom_domain: v})} />
          <Button label="Save brand" onClick={() => void run(() => api('/owner/agency/brand', 'PUT', brand), 'Brand saved.')} />
        </VStack>
      ) : null}
      <StatusLine text={status} />
    </Card>
  );
}
