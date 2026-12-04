import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {copyText} from './clipboard';
import {StatusLine} from './StatusLine';

type Field = {key: string; label: string; type: string; required: boolean; options: string[]};
type Form = {id: string; name: string; active: boolean; fields: Field[]; submissions: number};
const TYPES = ['text', 'email', 'phone', 'textarea', 'select', 'checkbox', 'consent'];
const snippet = (id: string) => `<script src="https://chat.trendibizz.com/api/v1/forms/${id}/embed.js" data-form="${id}" defer></script>`;

/** Build a form, paste one line on your website; each submission becomes an enquiry. Needs an email or phone field. */
export function Forms({token}: {token: string}) {
  const api = useApi(token);
  const [items, setItems] = useState<Form[]>([]);
  const [name, setName] = useState('');
  const [fields, setFields] = useState<Field[]>([]);
  const [label, setLabel] = useState('');
  const [type, setType] = useState('text');
  const [options, setOptions] = useState('');
  const [required, setRequired] = useState('no');
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api('/owner/forms') as {forms: Form[]}).forms); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load forms'); }
  }
  useEffect(() => { void load(); }, [token]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  function addField() {
    const clean = label.trim();
    if (!clean || !TYPES.includes(type.trim())) { setStatus('Give the field a label and a type: ' + TYPES.join(', ')); return; }
    const base = clean.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24) || 'field';
    const key = /^[a-z]/.test(base) ? base : 'f_' + base;
    if (fields.some((f) => f.key === key)) { setStatus('Two fields have the same name; reword one.'); return; }
    setFields([...fields, {key, label: clean, type: type.trim(), required: required.trim() === 'yes', options: options.split(',').map((o) => o.trim()).filter(Boolean)}]);
    setLabel(''); setOptions('');
  }

  return (
    <Card>
      <Heading level={2}>Forms</Heading>
      <Text size="sm" color="secondary">
        Build a contact form, then paste one line on your website. Every submission becomes an enquiry.
        Include an email or phone field. Name a field "Name" (type text) to fill the contact's name. A "consent" field records permission to contact.
      </Text>
      <VStack gap={2}>
        <TextInput label="Form name" value={name} onChange={setName} />
        <TextInput label="Field label" value={label} onChange={setLabel} />
        <TextInput label={`Field type (${TYPES.join(', ')})`} value={type} onChange={setType} />
        <TextInput label="Required? (yes or no)" value={required} onChange={setRequired} />
        <TextInput label="Choices for a select field, separated by commas" value={options} onChange={setOptions} />
        <Button label="Add field" onClick={addField} />
        {fields.map((f, i) => <Text key={f.key} size="sm">{i + 1}. {f.label} ({f.type}{f.required ? ', required' : ''})</Text>)}
        <Button label="Save form" variant="primary" onClick={() => {
          if (!name.trim() || !fields.length) { setStatus('Needs a name and at least one field.'); return; }
          void run(async () => { await api('/owner/forms', 'POST', {name: name.trim(), fields}); setName(''); setFields([]); }, 'Saved. Copy the embed line below onto your website.');
        }} />
      </VStack>
      {items.map((f) => (
        <VStack key={f.id} gap={1}>
          <HStack gap={2}>
            <Text>{f.name} — {f.fields.length} field(s), {f.submissions} submission(s){f.active ? '' : ' (off)'}</Text>
            <Button label="Copy embed line" onClick={() => void copyText(snippet(f.id)).then((ok) => setStatus(ok ? 'Embed line copied.' : 'Could not copy; select the line below.'))} />
            <Button label={f.active ? 'Turn off' : 'Turn on'} onClick={() => void run(() => api(`/owner/forms/${f.id}/active?active=${!f.active}`, 'PUT'), 'Updated.')} />
            <Button label="Delete" onClick={() => void run(() => api(`/owner/forms/${f.id}`, 'DELETE'), 'Deleted.')} />
          </HStack>
          <Text size="sm" color="secondary">{snippet(f.id)}</Text>
        </VStack>
      ))}
      <StatusLine text={status} />
    </Card>
  );
}
