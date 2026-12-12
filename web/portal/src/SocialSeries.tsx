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

type Series = {id: string; content: string; every: string; next_on: string; runs: number; max_runs: number | null; active: boolean};
type Acct = {id: string; network: string; display_name: string};

/** Repeating posts. Each due date makes a DRAFT in "Your posts" for you to approve; nothing is published by itself. */
export function SocialSeries({token, accounts}: {token: string; accounts: Acct[]}) {
  const api = useApi(token);
  const [series, setSeries] = useState<Series[]>([]);
  const [content, setContent] = useState('');
  const [every, setEvery] = useState('weekly');
  const [picked, setPicked] = useState<string[]>([]);
  const [status, setStatus] = useState('');

  async function load() {
    try { setSeries((await api('/owner/social/series') as {series: Series[]}).series); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load repeating posts'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  return (
    <Card>
      <Heading level={2}>Repeating posts</Heading>
      <Text size="sm" color="secondary">
        Each time one is due, a draft appears in your posts for you to approve. Nothing is published by itself.
      </Text>
      <VStack gap={2}>
        <TextArea label="Post text" value={content} onChange={setContent} />
        <TextInput label="How often (weekly, fortnightly, monthly, quarterly, yearly)" value={every} onChange={setEvery} />
        <HStack gap={2}>
          {accounts.map((a) => (
            <Button key={a.id} label={`${picked.includes(a.id) ? '✓ ' : ''}${a.display_name || a.network}`}
                    variant={picked.includes(a.id) ? 'primary' : 'secondary'}
                    onClick={() => setPicked(picked.includes(a.id) ? picked.filter((x) => x !== a.id) : [...picked, a.id])} />
          ))}
        </HStack>
        <Button label="Start repeating" variant="primary" onClick={() => {
          if (!content.trim() || !picked.length) { setStatus('Write the post and pick at least one account.'); return; }
          void run(async () => { await api('/owner/social/series', 'POST', {content, every: every.trim().toLowerCase(), account_ids: picked}); setContent(''); }, 'Started. The first draft appears on the next due date.');
        }} />
      </VStack>
      {series.map((s) => (
        <HStack key={s.id} gap={2}>
          <Text>{s.content.slice(0, 80)} — {s.every}, next {s.next_on}{s.active ? '' : ' (stopped)'}</Text>
          <Button label={s.active ? 'Stop' : 'Resume'} onClick={() => void run(() => api(`/owner/social/series/${s.id}/active?active=${!s.active}`, 'PUT'), 'Updated.')} />
          <Button label="Delete" onClick={() => void run(() => api(`/owner/social/series/${s.id}`, 'DELETE'), 'Deleted.')} />
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
