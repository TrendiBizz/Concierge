import {useEffectEvent} from 'react';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi} from './api';
import {StatusLine} from './StatusLine';

type Pack = {id: string; label: string; stages: string[]; workflows: string[]; saved_replies: string[]; form: string; products: string[]; custom_fields: string[]; reviews: string};

/** Industry starter packs: preload stage names, follow-ups, saved replies, a form, price-list items and review settings. Structure only. */
export function StarterPacks({token}: {token: string}) {
  const api = createApi(token);
  const [packs, setPacks] = useState<Pack[]>([]);
  const [applied, setApplied] = useState('');
  const [open, setOpen] = useState('');
  const [status, setStatus] = useState('');
  const onSyncEffect = useEffectEvent(() => {
    (api('/owner/starter-packs') as Promise<{packs: Pack[]; applied: string}>).then((d) => { setPacks(d.packs); setApplied(d.applied); }).catch((e) => setStatus(e instanceof Error ? e.message : 'Could not load starter packs'));
  });
  useEffect(() => onSyncEffect(), [token]);
  async function apply(p: Pack) {
    try {
      const r = await api(`/owner/starter-packs/${p.id}/apply`, 'POST', {}) as {added: Record<string, number>};
      const n = Object.values(r.added).reduce((a, b) => a + b, 0);
      setApplied(p.id);
      setStatus(n ? `${p.label} pack added (${n} items). Nothing was sent and no contacts were added.` : `You already had everything in the ${p.label} pack.`);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  return (
    <Card>
      <Heading level={2}>Starter packs</Heading>
      <Text size="sm" color="secondary">Pick your trade and we set up the boring parts: pipeline stage names, follow-up texts, saved replies, an enquiry form, a price list to fill in, and review replies. Anything you already have is left alone. No contacts are added and nothing is sent.</Text>
      {packs.map((p) => (
        <VStack key={p.id} gap={1}>
          <HStack gap={2} style={{flexWrap: 'wrap', alignItems: 'center'}}>
            <strong>{p.label}</strong>{applied === p.id ? <span>(applied)</span> : null}
            <Button label={open === p.id ? 'Hide what is in it' : 'See what is in it'} variant="secondary" onClick={() => setOpen(open === p.id ? '' : p.id)} />
            <Button label={`Use the ${p.label} pack`} variant="primary" onClick={() => void apply(p)} />
          </HStack>
          {open === p.id ? (
            <Text size="sm">Stages: {p.stages.join(' → ')}. Follow-ups: {p.workflows.join(', ')}. Saved replies: {p.saved_replies.join(', ')}. Form: {p.form}. Price list (switched off until you set prices): {p.products.join(', ')}. Extra contact fields: {p.custom_fields.join(', ')}. Reviews: {p.reviews}.</Text>
          ) : null}
        </VStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
