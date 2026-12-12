import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

export type CField = {key: string; label: string; type: string; options: string[]};
const TYPES = ['text', 'number', 'date', 'select', 'checkbox'];

/** Define extra fields for every contact (text, number, date YYYY-MM-DD, select, checkbox). */
export function CustomFieldDefs({token, onChange}: {token: string; onChange?: (f: CField[]) => void}) {
  const api = useApi(token);
  const [fields, setFields] = useState<CField[]>([]);
  const [label, setLabel] = useState('');
  const [type, setType] = useState('text');
  const [options, setOptions] = useState('');
  const [status, setStatus] = useState('');
  async function load() {
    try { const f = (await api('/owner/custom-fields') as {fields: CField[]}).fields; setFields(f); onChange?.(f); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load fields'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);
  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); } catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }
  return (
    <VStack gap={2}>
      <Text size="sm" color="secondary">Custom fields: extra details you keep on every contact.</Text>
      {fields.map((f) => (
        <HStack key={f.key} gap={2}>
          <Text size="sm">{f.label} ({f.type}{f.options.length ? ': ' + f.options.join(', ') : ''})</Text>
          <Button label="Remove" onClick={() => void run(() => api(`/owner/custom-fields/${f.key}`, 'DELETE'), 'Removed, and cleared from every contact.')} />
        </HStack>
      ))}
      <HStack gap={2}>
        <TextInput label="Field name" value={label} onChange={setLabel} />
        <TextInput label={`Type (${TYPES.join(', ')})`} value={type} onChange={setType} />
        <TextInput label="Choices, comma separated (select only)" value={options} onChange={setOptions} />
        <Button label="Add field" onClick={() => {
          if (!label.trim() || !TYPES.includes(type.trim())) { setStatus('Give it a name and a type: ' + TYPES.join(', ')); return; }
          void run(async () => { await api('/owner/custom-fields', 'POST', {label: label.trim(), type: type.trim(), options: options.split(',').map((o) => o.trim()).filter(Boolean)}); setLabel(''); setOptions(''); }, 'Added.');
        }} />
      </HStack>
      <StatusLine text={status} />
    </VStack>
  );
}

/** One contact's values; shown in the contact view. */
export function ContactCustom({token, caseKey}: {token: string; caseKey: string}) {
  const api = useApi(token);
  const [fields, setFields] = useState<CField[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [status, setStatus] = useState('');
  const onSyncEffect2 = useEffectEvent(() => {
    api(`/owner/contacts/${encodeURIComponent(caseKey)}/custom`).then((d) => {
      const r = d as {fields: CField[]; values: Record<string, unknown>};
      setFields(r.fields); setValues(Object.fromEntries(r.fields.map((f) => [f.key, r.values[f.key] === undefined ? '' : String(r.values[f.key])])));
    }).catch(() => setFields([]));
  });
  useEffect(() => onSyncEffect2(), [token, caseKey]);
  if (!fields.length) return null;
  return (
    <VStack gap={2}>
      <Text size="sm" color="secondary">Custom details (dates as YYYY-MM-DD; checkbox: yes or no)</Text>
      {fields.map((f) => (
        <TextInput key={f.key} label={f.label + (f.options.length ? ` (${f.options.join(' / ')})` : '')} value={values[f.key] ?? ''} onChange={(v) => setValues({...values, [f.key]: v})} />
      ))}
      <Button label="Save details" onClick={async () => {
        try { await api(`/owner/contacts/${encodeURIComponent(caseKey)}/custom`, 'PUT', {values}); setStatus('Saved.'); }
        catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
      }} />
      <StatusLine text={status} />
    </VStack>
  );
}
