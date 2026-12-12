import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Addon = {key: string; name: string; what: string; provisioning: string; build: string; missing: string; tab: string; status: string; can_request: boolean};
const BUILD: Record<string, string> = {built: 'Ready', partial: 'Partly ready', not_built: 'Not built yet'};
const STATUS: Record<string, string> = {included: 'Included', off: 'Off', requested: 'Requested, we will be in touch', enabled: 'On', disabled: 'Off'};

/** The extras other platforms charge for, and where each one stands here. Nothing is charged or bought from this page. */
export function Addons({token, onNavigate}: {token: string; onNavigate?: (tab: string) => void}) {
  const api = useApi(token);
  const [items, setItems] = useState<Addon[]>([]);
  const [note, setNote] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try { const d = await api('/owner/addons') as {addons: Addon[]; note: string}; setItems(d.addons); setNote(d.note); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load add-ons'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

  return (
    <Card>
      <Heading level={2}>Add-ons</Heading>
      <Text size="sm" color="secondary">{note} Ask for one and we will agree the price and setup with you first.</Text>
      <VStack gap={2}>
        {items.map((a) => (
          <VStack key={a.key} gap={1}>
            <HStack gap={2} style={{flexWrap: 'wrap'}}>
              <Text><b>{a.name}</b> — {STATUS[a.status] || a.status} — {BUILD[a.build]}</Text>
              {a.tab && (a.status === 'included' || a.status === 'enabled') && onNavigate && <Button label="Open" onClick={() => onNavigate(a.tab)} />}
              {a.can_request && <Button label="Ask for this" onClick={() => {
                void (async () => {
                  try { await api(`/owner/addons/${a.key}/request`, 'POST'); setStatus('Requested. We will contact you before anything is switched on or charged.'); await load(); }
                  catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
                })();
              }} />}
            </HStack>
            <Text size="sm" color="secondary">{a.what}{a.missing ? ` Still needed: ${a.missing}` : ''}</Text>
          </VStack>
        ))}
      </VStack>
      <StatusLine text={status} />
    </Card>
  );
}
