import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Member = {id: string; email: string; role: string; active: boolean; in_rotation: boolean; eligible: boolean};

/** New enquiries are handed to your team in turn. Viewers and switched-off people are skipped. */
export function RoundRobin({token}: {token: string}) {
  const api = useApi(token);
  const [enabled, setEnabled] = useState(false);
  const [members, setMembers] = useState<Member[]>([]);
  const [status, setStatus] = useState('');
  async function load() {
    try { const d = await api('/owner/round-robin') as {enabled: boolean; members: Member[]}; setEnabled(d.enabled); setMembers(d.members); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); } catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work (owners only)'); }
  }
  return (
    <Card>
      <Heading level={2}>Lead rotation</Heading>
      <Text size="sm" color="secondary">When on, each new enquiry is assigned to the next eligible team member in turn. Only editors and owners are eligible. It never changes an enquiry that already has an owner.</Text>
      <HStack gap={2}>
        <Text>Rotation is {enabled ? 'ON' : 'off'}</Text>
        <Button label={enabled ? 'Turn off' : 'Turn on'} variant="primary" onClick={() => void run(() => api('/owner/round-robin', 'PUT', {enabled: !enabled}), 'Updated. Applies to new enquiries.')} />
      </HStack>
      {members.map((m) => (
        <HStack key={m.id} gap={2}>
          <Text>{m.email} ({m.role}){m.active ? '' : ' - inactive'}{m.eligible ? '' : ' - not in rotation'}</Text>
          <Button label={m.in_rotation ? 'Take out' : 'Put in'} onClick={() => void run(() => api(`/owner/round-robin/members/${m.id}`, 'PUT', {in_rotation: !m.in_rotation}), 'Updated.')} />
        </HStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
