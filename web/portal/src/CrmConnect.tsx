import {useEffectEvent} from 'react';
import {useEffect, useState} from 'react';
import {Badge} from '@astryxdesign/core/Badge';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {VStack} from '@astryxdesign/core/VStack';
import {createApi} from './api';
import {StatusLine} from './StatusLine';

import {CRM_PROVIDERS} from './crmProviders';

type Item = {
  provider: string; label: string; enabled: boolean; method: string; unavailable_reason: string;
  status: string; account: string; last_error: string; last_sync_at: string | null;
};
type Support = {label: string; level: string; out: string; in: string; csv?: boolean; two_way?: boolean};
type Compat = {crms: Record<string, Support>; not_built: string[]};
type Detect = {
  suggestion: string | null;
  candidates: {crm: string; score: number; evidence: string[]; level: string}[];
  note: string;
};
type Mapping = {default: Record<string, string>; mapping: Record<string, string>; our_fields: string[]};

const FIELD_LABEL: Record<string, string> = {
  email: 'Email', phone: 'Phone', company: 'Company', first_name: 'First name', last_name: 'Last name',
};

/** Connect a CRM, map its fields, guess which CRM a business uses, and show what each one really does. */
export function CrmConnect({items, token, onChanged}: {items: Item[]; token: string; onChanged: () => Promise<void>}) {
  const api = createApi(token);
  const [compat, setCompat] = useState<Compat | null>(null);
  const [detect, setDetect] = useState<Detect | null>(null);
  const [confirmed, setConfirmed] = useState('');
  const [mapFor, setMapFor] = useState('');
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [showMatrix, setShowMatrix] = useState(false);
  const [sot, setSot] = useState<Record<string, boolean>>({});
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);

  const onSyncEffect = useEffectEvent(() => {
    (api('/owner/integrations/crm-compatibility') as Promise<Compat>).then(setCompat).catch(() => setCompat(null));
  });
  useEffect(() => onSyncEffect(), [token]);

  async function run<T>(fn: () => Promise<T>, fail: string): Promise<T | undefined> {
    setBusy(true);
    setStatus('');
    try { return await fn(); }
    catch (e) { setStatus(e instanceof Error ? e.message : fail); return undefined; }
    finally { setBusy(false); }
  }

  async function connect(provider: string) {
    const res = await run(() => api(`/owner/integrations/${provider}/connect`, 'POST', {}) as Promise<{authorize_url?: string}>, 'Could not connect');
    if (res?.authorize_url) window.location.href = res.authorize_url;
  }
  async function disconnect(provider: string, label: string) {
    const ok = await run(() => api(`/owner/integrations/${provider}`, 'DELETE'), 'Could not disconnect');
    if (ok) { setStatus(`Disconnected ${label}.`); if (mapFor === provider) setMapFor(''); await onChanged(); }
  }
  async function syncNow(provider: string, label: string) {
    const res = await run(() => api(`/owner/integrations/${provider}/sync-now`, 'POST', {}) as Promise<Record<string, number | string>>, 'Could not sync');
    if (res) {
      setStatus(res.error
        ? `Could not sync ${label}: ${String(res.error)}.`
        : `Synced ${label}: ${res.created ?? 0} new, ${res.updated ?? 0} updated, ${res.skipped ?? 0} unchanged.`);
      await onChanged();
    }
  }
  async function toggleSot(provider: string, label: string, enabled: boolean) {
    const res = await run(() => api(`/owner/integrations/${provider}/source-of-truth`, 'PUT', {enabled}) as Promise<{source_of_truth: boolean; note: string}>, 'Could not change this');
    if (res) { setSot((cur) => ({...cur, [provider]: res.source_of_truth})); setStatus(res.note || `${label} updated.`); }
  }
  const onSyncEffect2 = useEffectEvent(() => {
    for (const it of items) {
      if (it.status === 'connected' && ['hubspot', 'pipedrive', 'zoho', 'salesforce'].includes(it.provider)) {
        (api(`/owner/integrations/${it.provider}/source-of-truth`) as Promise<{source_of_truth: boolean}>)
          .then((r) => setSot((cur) => ({...cur, [it.provider]: r.source_of_truth}))).catch(() => undefined);
      }
    }
  });
  useEffect(() => onSyncEffect2(), [items, token]);
  async function openMapping(provider: string) {
    if (mapFor === provider) { setMapFor(''); return; }
    const res = await run(() => api(`/owner/integrations/${provider}/mapping`) as Promise<Mapping>, 'Could not load the field mapping');
    if (res) { setMapping(res); setDraft({...res.mapping}); setMapFor(provider); }
  }
  async function saveMapping() {
    const res = await run(() => api(`/owner/integrations/${mapFor}/mapping`, 'PUT', {mapping: draft}) as Promise<{mapping: Record<string, string>}>, 'Could not save the field mapping');
    if (res) { setDraft(res.mapping); setStatus('Field mapping saved.'); }
  }
  async function findMine() {
    const res = await run(() => api('/owner/integrations/crm-detect') as Promise<Detect>, 'Could not check for your CRM');
    if (res) { setDetect(res); setConfirmed(''); }
  }
  async function confirmCrm(crm: string) {
    const res = await run(() => api('/owner/integrations/crm-detect/confirm', 'POST', {crm}) as Promise<{crm: string; enabled: boolean; level: string}>, 'Could not save your choice');
    if (res) setConfirmed(res.crm);
  }

  const byProvider = Object.fromEntries(items.map((i) => [i.provider, i]));
  const supportOf = (p: string) => compat?.crms[p];
  const label = (p: string) => byProvider[p]?.label || supportOf(p)?.label || p;

  return (
    <VStack gap={3}>
      <StatusLine text={status} />
      <Heading level={3}>Connect your CRM</Heading>

      <Card>
        <VStack gap={2} style={{padding: 16}}>
          <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap'}}>
            <Text>Not sure which CRM you use? We can guess from your email domain and website. Nothing is connected until you choose.</Text>
            <Button label="Find my CRM" variant="secondary" isDisabled={busy} onClick={() => void findMine()} />
          </HStack>
          {detect ? (
            detect.candidates.length ? (
              <VStack gap={2} role="list" aria-label="CRM guesses">
                {detect.candidates.map((c) => (
                  <HStack key={c.crm} gap={2} role="listitem" style={{justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap'}}>
                    <VStack gap={0}>
                      <Text><strong>{label(c.crm)}</strong>{c.crm === detect.suggestion ? ' (best guess)' : ''}</Text>
                      <Text>{c.evidence.join('; ')}</Text>
                    </VStack>
                    {confirmed === c.crm
                      ? <Badge label="Your choice" variant="success" />
                      : <Button label={`It is ${label(c.crm)}`} variant="secondary" isDisabled={busy} onClick={() => void confirmCrm(c.crm)} />}
                  </HStack>
                ))}
              </VStack>
            ) : <Text>No clear sign of a CRM. Pick yours from the list below, or connect any CRM through Zapier, Make or the signed webhook.</Text>
          ) : null}
          {detect ? <Text>{detect.note}</Text> : null}
        </VStack>
      </Card>

      {CRM_PROVIDERS.map((p) => {
        const item = byProvider[p];
        if (!item) return null;
        const connected = item.status === 'connected';
        const sup = supportOf(p);
        return (
          <Card key={p}>
            <VStack gap={2} style={{padding: 16}}>
              <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap'}}>
                <HStack gap={2} style={{alignItems: 'center', flexWrap: 'wrap'}}>
                  <Heading level={4}>{item.label}</Heading>
                  <Badge
                    label={connected ? 'Connected' : item.enabled ? 'Available' : 'Not switched on yet'}
                    variant={connected ? 'success' : item.enabled ? 'info' : 'warning'}
                  />
                  {sup ? <Badge label={sup.level === 'native' ? 'Two-way sync' : sup.level} variant="info" /> : null}
                </HStack>
                <HStack gap={2} style={{flexWrap: 'wrap'}}>
                  {connected ? (
                    <>
                      <Button label="Sync now" variant="secondary" isDisabled={busy} onClick={() => void syncNow(p, item.label)} />
                      {!['jobber', 'xero', 'quickbooks'].includes(p) ? (
                        <Button label={mapFor === p ? 'Hide field mapping' : 'Field mapping'} variant="secondary" isDisabled={busy} onClick={() => void openMapping(p)} />
                      ) : null}
                      {['hubspot', 'pipedrive', 'zoho', 'salesforce'].includes(p) ? (
                        <Button label={sot[p] ? `Stop using ${item.label} as my source of truth` : `Use ${item.label} as my source of truth`}
                          variant="secondary" isDisabled={busy} onClick={() => void toggleSot(p, item.label, !sot[p])} />
                      ) : null}
                      <Button label={`Disconnect ${item.label}`} variant="secondary" isDisabled={busy} onClick={() => void disconnect(p, item.label)} />
                    </>
                  ) : item.enabled ? (
                    <Button label={`Connect ${item.label}`} variant="primary" isDisabled={busy} onClick={() => void connect(p)} />
                  ) : null}
                </HStack>
              </HStack>
              {!item.enabled && item.unavailable_reason ? <Text>Connecting is switched off until Trendi adds the {item.label} app credentials ({item.unavailable_reason}).</Text> : null}
              {connected && item.account ? <Text>Account: {item.account}{item.last_sync_at ? ` · last sync ${item.last_sync_at.slice(0, 16).replace('T', ' ')}` : ' · not synced yet'}</Text> : null}
              {sot[p] ? <Text>{item.label} is the source of truth: name, email, phone and company come from {item.label} on every call, chat and quote. Edits to them here are not sent back. If {item.label} is slow or down, Concierge uses its saved copy.</Text> : null}
              {item.last_error ? <Text>Last error: {item.last_error}</Text> : null}
              {p === 'jobber' && connected ? <Text>Jobber client fields are fixed, so there is no field mapping.</Text> : null}
              {mapFor === p && mapping ? (
                <VStack gap={2} role="group" aria-label={`${item.label} field mapping`}>
                  <Text>Say which {item.label} field holds each of ours. Leave the default unless your CRM uses custom fields.</Text>
                  <HStack gap={2} style={{alignItems: 'flex-end', flexWrap: 'wrap'}}>
                    {mapping.our_fields.map((f) => (
                      <TextInput
                        key={f}
                        label={FIELD_LABEL[f] || f}
                        value={draft[f] ?? ''}
                        placeholder={mapping.default[f]}
                        onChange={(v) => setDraft({...draft, [f]: v})}
                      />
                    ))}
                    <Button label="Save mapping" variant="primary" isDisabled={busy} onClick={() => void saveMapping()} />
                  </HStack>
                </VStack>
              ) : null}
            </VStack>
          </Card>
        );
      })}

      <HStack gap={2} style={{alignItems: 'center'}}>
        <Button label={showMatrix ? 'Hide what each CRM really does' : 'What each CRM really does'} variant="secondary" onClick={() => setShowMatrix(!showMatrix)} />
      </HStack>
      {showMatrix && compat ? (
        <Card>
          <VStack gap={3} style={{padding: 16}}>
            {Object.entries(compat.crms).map(([k, c]) => (
              <VStack key={k} gap={0}>
                <Text><strong>{c.label}</strong> · {c.level}</Text>
                <Text>Out of Concierge: {c.out}</Text>
                <Text>Into Concierge: {c.in}</Text>
              </VStack>
            ))}
            <VStack gap={1}>
              <Heading level={4}>Not built or not verified</Heading>
              {compat.not_built.map((n) => <Text key={n}>{n}</Text>)}
            </VStack>
          </VStack>
        </Card>
      ) : null}
    </VStack>
  );
}
