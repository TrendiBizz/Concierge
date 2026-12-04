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

type Row = {number: string; label: string; enabled: boolean; calls: number; leads: number};

/** Label each number you already have with where it is published; see calls and enquiries per source. Never buys a number. */
export function CallTracking({token}: {token: string}) {
  const api = useApi(token);
  const [rows, setRows] = useState<Row[]>([]);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [status, setStatus] = useState('');

  async function load() {
    try {
      const r = (await api('/owner/call-tracking?days=30') as {numbers: Row[]}).numbers;
      setRows(r); setLabels(Object.fromEntries(r.map((n) => [n.number, n.label])));
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load numbers'); }
  }
  useEffect(() => { void load(); }, [token]);

  return (
    <Card>
      <Heading level={2}>Call tracking</Heading>
      <Text size="sm" color="secondary">
        Publish each of your numbers in a different place (Google Ads, a flyer, the van) and name it here.
        Each call, and the enquiry it creates, is counted against the number that was dialled. Last 30 days.
        This page never buys or adds numbers; ask us to connect another one you own.
      </Text>
      {rows.length === 0 && <Text size="sm">No phone numbers are connected yet.</Text>}
      <VStack gap={2}>
        {rows.map((n) => (
          <HStack key={n.number} gap={2}>
            <Text>{n.number} — {n.calls} call(s), {n.leads} enquiry(ies){n.enabled ? '' : ' (off)'}</Text>
            <TextInput label="Source name" value={labels[n.number] ?? ''} onChange={(v) => setLabels({...labels, [n.number]: v})} />
            <Button label="Save" onClick={async () => {
              try { await api(`/owner/call-tracking/${encodeURIComponent(n.number)}`, 'PUT', {label: labels[n.number] ?? ''}); setStatus('Saved. Applies to calls from now on.'); await load(); }
              catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
            }} />
          </HStack>
        ))}
      </VStack>
      <StatusLine text={status} />
    </Card>
  );
}
