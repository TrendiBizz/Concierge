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
import {copyText} from './clipboard';
import {StatusLine} from './StatusLine';

type ShowIf = {key: string; op: string; value: string};
type Field = {key: string; label: string; type: string; required: boolean; options: string[]; show_if?: ShowIf | null; correct?: string[]; points?: number};
type Form = {id: string; name: string; active: boolean; fields: Field[]; submissions: number; kind?: string};
type Results = {name: string; kind: string; responses: number; average_score?: number; max_score?: number; pass_rate?: number;
  questions: {key: string; label: string; type: string; answered: number; counts?: Record<string, number>; average?: number | null; latest?: string[]}[]};
const TYPES = ['text', 'email', 'phone', 'textarea', 'select', 'checkbox', 'consent', 'rating'];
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
  const [kind, setKind] = useState('form');
  const [passMark, setPassMark] = useState('');
  const [showIf, setShowIf] = useState('');
  const [correct, setCorrect] = useState('');
  const [points, setPoints] = useState('');
  const [results, setResults] = useState<Results | null>(null);
  const [status, setStatus] = useState('');

  async function load() {
    try { setItems((await api('/owner/forms') as {forms: Form[]}).forms); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load forms'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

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
    // show-if is typed as "question label = answer" (or "question label filled"), and must name an earlier field
    let cond: ShowIf | null = null;
    if (showIf.trim()) {
      const m = showIf.match(/^(.+?)\s*(=|!=|contains|filled)\s*(.*)$/i);
      const target = m && fields.find((f) => f.label.toLowerCase() === m[1].trim().toLowerCase());
      if (!m || !target) { setStatus('Show-if must look like: Question label = answer, and name a field above this one.'); return; }
      cond = {key: target.key, op: m[2] === '=' ? 'eq' : m[2] === '!=' ? 'neq' : m[2].toLowerCase(), value: m[3].trim()};
    }
    const pts = Number(points) || 0;
    setFields([...fields, {key, label: clean, type: type.trim(), required: required.trim() === 'yes', options: options.split(',').map((o) => o.trim()).filter(Boolean),
      show_if: cond, correct: kind === 'quiz' ? correct.split(',').map((o) => o.trim()).filter(Boolean) : [], points: kind === 'quiz' ? pts : 0}]);
    setLabel(''); setOptions(''); setShowIf(''); setCorrect(''); setPoints('');
  }

  return (
    <Card>
      <Heading level={2}>Forms</Heading>
      <Text size="sm" color="secondary">
        Build a contact form, then paste one line on your website. Every submission becomes an enquiry.
        Include an email or phone field. Name a field "Name" (type text) to fill the contact's name. A "consent" field records permission to contact.
      </Text>
      <VStack gap={2}>
        <TextInput label="Kind (form, survey or quiz)" value={kind} onChange={setKind} />
        {kind === 'quiz' ? <TextInput label="Pass mark (points, optional)" value={passMark} onChange={setPassMark} /> : null}
        <TextInput label="Form name" value={name} onChange={setName} />
        <TextInput label="Field label" value={label} onChange={setLabel} />
        <TextInput label={`Field type (${TYPES.join(', ')})`} value={type} onChange={setType} />
        <TextInput label="Required? (yes or no)" value={required} onChange={setRequired} />
        <TextInput label="Choices for a select field, separated by commas" value={options} onChange={setOptions} />
        <TextInput label="Show only if (optional), e.g. Type of job = Quote" value={showIf} onChange={setShowIf} />
        {kind === 'quiz' ? <TextInput label="Right answer(s), comma separated (for a quiz question; use yes for a checkbox)" value={correct} onChange={setCorrect} /> : null}
        {kind === 'quiz' ? <TextInput label="Points for a right answer" value={points} onChange={setPoints} /> : null}
        <Button label="Add field" onClick={addField} />
        {fields.map((f, i) => <Text key={f.key} size="sm">{i + 1}. {f.label} ({f.type}{f.required ? ', required' : ''}{f.show_if ? `, shown if ${f.show_if.key} ${f.show_if.op} ${f.show_if.value}` : ''}{f.points ? `, ${f.points} pts` : ''})</Text>)}
        <Button label="Save form" variant="primary" onClick={() => {
          if (!name.trim() || !fields.length) { setStatus('Needs a name and at least one field.'); return; }
          if (!['form', 'survey', 'quiz'].includes(kind.trim())) { setStatus('Kind must be form, survey or quiz.'); return; }
          void run(async () => { await api('/owner/forms', 'POST', {name: name.trim(), fields, kind: kind.trim(), pass_mark: kind === 'quiz' && passMark.trim() ? Number(passMark) : null}); setName(''); setFields([]); }, 'Saved. Copy the embed line below onto your website.');
        }} />
      </VStack>
      {items.map((f) => (
        <VStack key={f.id} gap={1}>
          <HStack gap={2}>
            <Text>{f.name}{f.kind && f.kind !== 'form' ? ` (${f.kind})` : ''} — {f.fields.length} field(s), {f.submissions} submission(s){f.active ? '' : ' (off)'}</Text>
            <Button label="Copy embed line" onClick={() => void copyText(snippet(f.id)).then((ok) => setStatus(ok ? 'Embed line copied.' : 'Could not copy; select the line below.'))} />
            <Button label={f.active ? 'Turn off' : 'Turn on'} onClick={() => void run(() => api(`/owner/forms/${f.id}/active?active=${!f.active}`, 'PUT'), 'Updated.')} />
            {f.kind && f.kind !== 'form' ? <Button label="Results" onClick={() => void api(`/owner/forms/${f.id}/results`).then((x) => setResults(x as Results)).catch((e) => setStatus(e instanceof Error ? e.message : 'Could not load results'))} /> : null}
            <Button label="Delete" onClick={() => void run(() => api(`/owner/forms/${f.id}`, 'DELETE'), 'Deleted.')} />
          </HStack>
          <Text size="sm" color="secondary">{snippet(f.id)}</Text>
        </VStack>
      ))}
      {results ? (
        <VStack gap={1}>
          <Heading level={3}>{results.name}: {results.responses} response(s)</Heading>
          {results.average_score != null ? <Text>Average score {results.average_score} of {results.max_score}{results.pass_rate != null ? `, pass rate ${results.pass_rate}%` : ''}</Text> : null}
          {results.questions.map((q) => (
            <Text key={q.key} size="sm">{q.label} ({q.answered} answered): {q.average != null ? `average ${q.average}. ` : ''}{q.counts ? Object.entries(q.counts).map(([k, v]) => `${k}: ${v}`).join(', ') : (q.latest || []).join(' | ')}</Text>
          ))}
          <Button label="Close results" onClick={() => setResults(null)} />
        </VStack>
      ) : null}
      <StatusLine text={status} />
    </Card>
  );
}
