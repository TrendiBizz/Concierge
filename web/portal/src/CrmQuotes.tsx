import {scheduleLoad} from './scheduleLoad';
import {useEffectEvent} from 'react';
import {useEffect, useState} from 'react';
import {describeFailure} from './api';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Badge} from '@astryxdesign/core/Badge';
import {Table, proportional} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {HStack} from '@astryxdesign/core/HStack';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {Timestamp} from '@astryxdesign/core/Timestamp';
import {DateTimeInput} from '@astryxdesign/core/DateTimeInput';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {MoreMenu} from '@astryxdesign/core/MoreMenu';
import {StatusLine} from './StatusLine';
import {ContactCustom, CustomFieldDefs, type CField} from './CustomFields';

type Lead = {id: string; name?: string; email?: string; phone?: string; channel: string; status: string;
  created_at: string; message?: string; value_cents?: number; lost_reason?: string; next_action_at?: string;
  score?: number; score_label?: string; scored_at?: string | null; score_reasons?: string[]; notes?: string;
  category?: string; contact_preference?: string; callback_requested?: boolean; callback_when?: string};
type Todo = {id: number; title: string; notes?: string; due_at?: string; status: string; kind?: string; lead_id?: string};
type LeadEvent = {id: number; kind: string; from_status?: string; to_status?: string; body?: string; actor?: string; created_at: string};

function toLocalInput(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// What the salesperson can move a deal to. These are the same five stages the API and the
// dashboard already use, in the order a job actually travels.
const STAGES: {value: string; label: string}[] = [
  {value: 'new', label: 'New'},
  {value: 'contacted', label: 'Contacted'},
  {value: 'booked', label: 'Booked'},
  {value: 'won', label: 'Won'},
  {value: 'lost', label: 'Lost'},
];
type Turn = {role: string; content: string};

function useApi(token: string) {
  return async function api(path: string, method = 'GET', body?: unknown) {
    const response = await fetch(path, {method, headers: {'Accept': 'application/json', ...(body !== undefined ? {'Content-Type': 'application/json'} : {}), Authorization: 'Bearer ' + token}, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store'});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(describeFailure(response.status, data));
    return data;
  };
}

function money(cents: number, currency: string) {
  return new Intl.NumberFormat('en-NZ', {style: 'currency', currency: currency || 'NZD'}).format((cents || 0) / 100);
}

export function Crm({token}: {token: string}) {
  const api = useApi(token);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [currency, setCurrency] = useState('NZD');
  const [appointments, setAppointments] = useState<Record<string, unknown>[]>([]);
  const [query, setQuery] = useState('');
  const [stageFilter, setStageFilter] = useState('');
  const [channelFilter, setChannelFilter] = useState('');
  const [transcripts, setTranscripts] = useState<Record<string, Turn[]>>({});
  const [history, setHistory] = useState<Record<string, LeadEvent[]>>({});
  const [todoList, setTodoList] = useState<Todo[]>([]);
  const [newTodo, setNewTodo] = useState('');
  const [newTodoDue, setNewTodoDue] = useState('');
  const [editing, setEditing] = useState<string | null>(null);
  const [status, setStatus] = useState('');

  async function loadTodos() {
    try { setTodoList(await api('/owner/tasks?status=open') as Todo[]); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load your to-dos'); }
  }

  const onLoadTodosEffect = useEffectEvent(() => {
    api('/owner/crm').then((data) => {
      setLeads((data.leads || []) as Lead[]);
      setAppointments((data.appointments || []) as Record<string, unknown>[]);
      if (data.currency) setCurrency(String(data.currency));
    }).catch((e) => setStatus(e instanceof Error ? e.message : 'Could not load enquiries'));
    loadTodos();
  });
  useEffect(() => scheduleLoad(onLoadTodosEffect), [token]);

  async function saveLead(lead: Lead, fields: Record<string, unknown>) {
    setStatus('Saving…');
    try {
      await api('/owner/crm/leads/' + lead.id, 'PATCH', fields);
      setLeads((current) => current.map((row) => row.id === lead.id ? {...row, ...fields} as Lead : row));
      setStatus('Saved. The pipeline and your dashboard use this straight away.');
      setEditing(null);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save that'); }
  }

  async function addTodo() {
    if (!newTodo.trim()) { setStatus('Say what needs doing first.'); return; }
    try {
      await api('/owner/tasks', 'POST', {title: newTodo.trim(),
        due_at: newTodoDue ? new Date(newTodoDue).toISOString() : null});
      setNewTodo(''); setNewTodoDue('');
      setStatus('Added. It is on your list until you tick it off.');
      await loadTodos();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not add that to-do'); }
  }

  async function finishTodo(todo: Todo) {
    try {
      await api('/owner/tasks/' + todo.id, 'PATCH', {status: 'done'});
      setTodoList((current) => current.filter((row) => row.id !== todo.id));
      setStatus('Done — ticked off your list.');
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not tick that off'); }
  }

  async function transcript(id: string) {
    if (transcripts[id]) return;
    try {
      const turns = await api('/owner/crm/leads/' + id + '/transcript') as Turn[];
      setTranscripts({...transcripts, [id]: turns});
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Transcript unavailable'); }
  }

  async function loadHistory(id: string) {
    try {
      const data = await api('/owner/crm/leads/' + id + '/events') as {events?: LeadEvent[]};
      setHistory({...history, [id]: data.events || []});
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Stage history unavailable'); }
  }

  const channels = Array.from(new Set(leads.map((l) => l.channel || 'chat'))).sort();
  const shown = leads.filter((lead) => {
    if (stageFilter && (lead.status || 'new') !== stageFilter) return false;
    if (channelFilter && (lead.channel || 'chat') !== channelFilter) return false;
    const text = [lead.name, lead.email, lead.phone, lead.message, lead.notes].filter(Boolean).join(' ').toLowerCase();
    return !query || text.includes(query.toLowerCase());
  });

  return (
    <div>
      <p style={{fontSize: 15}}>Every enquiry from chat, email, SMS and the phone lands here, with the conversation and the next step. Reply, quote or book from the same card.</p>
      <HStack gap={2} vAlign="end" style={{flexWrap: 'wrap', marginBottom: 12}}>
        <div style={{flex: 1, minWidth: 220}}>
          <TextInput label="Search enquiries" value={query} onChange={setQuery} />
        </div>
        <label style={{display: 'block'}}>
          Stage
          <select aria-label="Filter by stage" value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} style={{display: 'block', padding: 8, borderRadius: 6}}>
            <option value="">All stages</option>
            {STAGES.map((stage) => <option key={stage.value} value={stage.value}>{stage.label}</option>)}
          </select>
        </label>
        <label style={{display: 'block'}}>
          Channel
          <select aria-label="Filter by channel" value={channelFilter} onChange={(e) => setChannelFilter(e.target.value)} style={{display: 'block', padding: 8, borderRadius: 6}}>
            <option value="">All channels</option>
            {channels.map((ch) => <option key={ch} value={ch}>{ch}</option>)}
          </select>
        </label>
      </HStack>
      <Table
        data={shown as unknown as Record<string, unknown>[]}
        idKey="id"
        density="compact"
        columns={[
          {key: 'name', header: 'Who', width: proportional(2, {minWidth: 180}), renderCell: (row) => (
            <VStack gap={1}>
              <HStack gap={2} vAlign="center" style={{flexWrap: 'wrap'}}>
                <strong>{String(row.name || row.email || row.phone || 'Enquiry')}</strong>
                {row.score_label && row.scored_at && !(row.score_label === 'cold' && !row.score) ? (
                  <Badge
                    label={`${String(row.score_label)}${row.score !== undefined ? ' ' + String(row.score) : ''}`}
                    variant={row.score_label === 'hot' ? 'error' : row.score_label === 'warm' ? 'warning' : 'neutral'}
                  />
                ) : null}
                {row.category ? <Badge label={String(row.category)} variant={row.category === 'complaint' ? 'error' : 'info'} /> : null}
                {row.callback_requested ? <Badge label={'call back' + (row.callback_when ? ': ' + String(row.callback_when) : '')} variant="warning" /> : null}
                {row.contact_preference && !row.callback_requested ? <Badge label={'prefers ' + String(row.contact_preference)} variant="neutral" /> : null}
              </HStack>
              <span style={{fontSize: 12}}>
                {row.phone ? <a href={'tel:' + String(row.phone)} style={{marginRight: 8}}>{String(row.phone)}</a> : null}
                {row.email ? <a href={'mailto:' + String(row.email)}>{String(row.email)}</a> : null}
              </span>
              {editing === String(row.id) ? (
                <input type="text" defaultValue={String(row.notes || '')} placeholder="Internal notes…"
                       aria-label="Enquiry notes" style={{padding: 6, borderRadius: 6, width: '100%'}}
                       onBlur={(event) => {
                         if (event.target.value !== String(row.notes || '')) {
                           void saveLead(row as unknown as Lead, {notes: event.target.value});
                         }
                       }} />
              ) : (row.notes ? <span style={{fontSize: 12, opacity: 0.75}}>{String(row.notes)}</span> : null)}
              <Timestamp value={String(row.created_at || '')} format="date_time" type="supporting" />
            </VStack>
          )},
          {key: 'channel', header: 'Came in by', width: proportional(1, {minWidth: 110}), renderCell: (row) => <Badge label={String(row.channel || 'chat')} />},
          {key: 'status', header: 'Stage', width: proportional(1, {minWidth: 150}), renderCell: (row) => (
            editing === String(row.id) ? (
              <select value={String(row.status || 'new')} aria-label="Deal stage"
                      onChange={(event) => void saveLead(row as unknown as Lead, {status: event.target.value})}
                      style={{padding: 6, borderRadius: 6}}>
                {STAGES.map((stage) => <option key={stage.value} value={stage.value}>{stage.label}</option>)}
              </select>
            ) : <Badge label={String(row.status || 'new')} variant={row.status === 'won' ? 'success' : row.status === 'lost' ? 'error' : row.status === 'new' ? 'info' : 'neutral'} />
          )},
          {key: 'value_cents', header: 'Value', width: proportional(1, {minWidth: 120}), renderCell: (row) => (
            editing === String(row.id) ? (
              <input type="number" min={0} defaultValue={Math.round(Number(row.value_cents || 0) / 100)}
                     aria-label="Deal value in dollars" style={{width: 100, padding: 6, borderRadius: 6}}
                     onBlur={(event) => {
                       const cents = Math.round(Number(event.target.value || 0) * 100);
                       if (cents !== Number(row.value_cents || 0)) void saveLead(row as unknown as Lead, {value_cents: cents});
                     }} />
            ) : (Number(row.value_cents || 0) ? money(Number(row.value_cents), currency) : <span style={{opacity: 0.6}}>not set</span>)
          )},
          {key: 'next_action_at', header: 'Next step', width: proportional(1, {minWidth: 160}), renderCell: (row) => (
            editing === String(row.id) ? (
              <input type="datetime-local" aria-label="Next step due"
                     defaultValue={toLocalInput(row.next_action_at ? String(row.next_action_at) : undefined)}
                     onBlur={(event) => {
                       const iso = event.target.value ? new Date(event.target.value).toISOString() : null;
                       if (iso !== (row.next_action_at || null)) void saveLead(row as unknown as Lead, {next_action_at: iso});
                     }}
                     style={{padding: 6, borderRadius: 6}} />
            ) : (row.next_action_at ? <Timestamp value={String(row.next_action_at)} format="date_time" /> : <span style={{opacity: 0.6}}>none</span>)
          )},
          {key: 'id', header: '', width: proportional(1, {minWidth: 120}), renderCell: (row) => (
            <HStack gap={2} vAlign="center">
              <Button label={editing === String(row.id) ? 'Done' : 'Edit'} variant="secondary"
                      onClick={() => setEditing(editing === String(row.id) ? null : String(row.id))} />
              <MoreMenu label="More actions for this enquiry" items={[
                {label: 'Edit the deal', onClick: () => setEditing(String(row.id))},
                {label: 'Open the conversation', onClick: () => transcript(String(row.id))},
                {label: 'View stage history', onClick: () => void loadHistory(String(row.id))},
              ]} />
            </HStack>
          )},
        ] as TableColumn<Record<string, unknown>>[]}
      />
      {!shown.length ? (
        query.trim() ? (
          <div className="c-empty"><strong>No enquiries match "{query}"</strong>
            <p>Clear the search to see them all. Nothing has been deleted.</p></div>
        ) : (
          <div className="c-empty"><strong>No enquiries yet — that is normal on day one</strong><p>When someone messages the chat window, emails you or rings, the enquiry lands here with their details already filled in.</p></div>
        )
      ) : null}
      {Object.entries(transcripts).map(([id, turns]) => (
        <Card key={id}>
          <Heading level={2}>Conversation</Heading>
          {turns.length ? turns.map((turn, index) => (
            <p key={index}><strong>{turn.role === 'user' ? 'Customer' : 'Concierge'}:</strong> {turn.content}</p>
          )) : <p>No saved transcript.</p>}
        </Card>
      ))}
      {Object.entries(history).map(([id, events]) => (
        <Card key={'hist-' + id}>
          <Heading level={2}>Stage &amp; note history</Heading>
          {events.length ? events.map((ev) => (
            <p key={ev.id} style={{borderBottom: '1px solid var(--color-border)', paddingBottom: 6}}>
              <strong>{ev.kind}</strong>{ev.from_status || ev.to_status ? ` (${ev.from_status || '—'} → ${ev.to_status || '—'})` : ''}
              {ev.actor ? ` · ${ev.actor}` : ''} · <Timestamp value={ev.created_at} format="date_time" type="supporting" />
              {ev.body ? <><br />{ev.body}</> : null}
            </p>
          )) : <p>No stage changes recorded yet.</p>}
        </Card>
      ))}
      <div style={{display: 'flex', gap: 24, marginTop: 24, flexWrap: 'wrap'}}>
        <div><Heading level={2}>Appointments</Heading>{appointments.length ? appointments.map((a, i) => {
          const when = String(a.starts_at || a.start_at || a.start || '');
          return (
            <p key={i}>
              <strong>{String(a.title || a.name || 'Appointment')}</strong>
              {when ? <> · <Timestamp value={when} format="date_time" /></> : null}
              {a.status ? <> · <Badge label={String(a.status)} variant={a.status === 'booked' ? 'info' : a.status === 'completed' ? 'success' : 'neutral'} /></> : null}
            </p>
          );
        }) : <p style={{opacity: 0.75}}>Nothing booked yet. When a customer books from your chat window or your page, it lands here.</p>}</div>
        <div style={{flex: 1, minWidth: 320}}>
          <Heading level={2}>What needs doing</Heading>
          <HStack gap={2} vAlign="end" style={{flexWrap: 'wrap'}}>
            <TextInput label="Add a to-do" value={newTodo} onChange={setNewTodo}
                       placeholder="ring Jo back about the driveway" />
            <DateTimeInput label="Due (optional)" value={(newTodoDue || undefined) as never}
                           onChange={(value) => setNewTodoDue(String(value || ''))} />
            <Button label="Add to-do" variant="primary" onClick={() => void addTodo()} />
          </HStack>
          {todoList.length ? (
            <VStack gap={2}>
              {todoList.map((todo) => (
                <HStack key={todo.id} gap={3} vAlign="center" style={{flexWrap: 'wrap'}}>
                  <CheckboxInput label={todo.title || 'To-do'} value={false}
                                 onChange={() => void finishTodo(todo)} />
                  {todo.due_at ? <Timestamp value={todo.due_at} format="date_time" type="supporting" /> : null}
                </HStack>
              ))}
            </VStack>
          ) : <p style={{opacity: 0.75}}>Nothing waiting on you. A follow-up appears here automatically when an enquiry goes quiet.</p>}
        </div>
      </div>
      {<StatusLine text={status} />}
    </div>
  );
}


type TimelineEvent = {channel: string; channel_label?: string; direction: string; body: string; occurred_at?: string | null};
type Contact = {case_key: string; label: string; company?: string; primary_phone?: string; primary_email?: string;
  channels: string[]; event_count: number; automation_paused: boolean; last_at?: string | null; tags?: string[]};
type ContactDetail = Contact & {event_count: number; channels: string[]; events: TimelineEvent[];
  enquiries: {id: string; status: string; channel: string; message: string; created_at?: string | null}[];
  appointments: {starts_at?: string | null; status: string; name: string}[]};

export function Contacts({token}: {token: string}) {
  const [showFields, setShowFields] = useState(false);   // field setup lives behind a button: the list comes first
  const api = useApi(token);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [selected, setSelected] = useState<ContactDetail | null>(null);
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('');
  const [reason, setReason] = useState('');
  const [addresses, setAddresses] = useState<{id: number; kind: string; value: string; label: string; source: string}[]>([]);
  const [newKind, setNewKind] = useState('phone');
  const [newValue, setNewValue] = useState('');
  const [team, setTeam] = useState<{id: string; email: string}[]>([]);
  const [companyList, setCompanyList] = useState<{id: string; name: string}[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [bulkOwner, setBulkOwner] = useState('');
  const [tagFilter, setTagFilter] = useState('');
  const [allTags, setAllTags] = useState<{tag: string; count: number}[]>([]);
  const [views, setViews] = useState<{id: string; name: string; filters: {q?: string; tag?: string}}[]>([]);
  const [bulkTag, setBulkTag] = useState('');
  const [cfFields, setCfFields] = useState<CField[]>([]);
  const [cfKey, setCfKey] = useState('');
  const [cfValue, setCfValue] = useState('');

  async function loadTagsAndViews() {
    api('/owner/contacts/tags').then((d) => setAllTags((d as {tags: {tag: string; count: number}[]}).tags || [])).catch(() => setAllTags([]));
    api('/owner/saved-views').then((d) => setViews((d as {views: typeof views}).views || [])).catch(() => setViews([]));
  }
  const onLoadTagsAndViewsEffect2 = useEffectEvent(() => { void loadTagsAndViews(); });
  useEffect(() => onLoadTagsAndViewsEffect2(), [token]);

  async function bulkTagging(remove: boolean) {
    const tag = bulkTag.trim();
    if (!picked.length || !tag) { setStatus('Tick people and type a tag first.'); return; }
    try {
      const r = await api('/owner/contacts/bulk-tags', 'POST', {case_keys: picked, [remove ? 'remove' : 'add']: [tag]}) as {updated: number};
      setStatus((remove ? 'Removed' : 'Added') + ' tag "' + tag + '" on ' + r.updated + '.');
      setPicked([]); await load(query); await loadTagsAndViews();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not change tags'); }
  }

  async function saveView() {
    const name = window.prompt('Name this list (for example: Hot leads)');
    if (!name || !name.trim()) return;
    try {
      await api('/owner/saved-views', 'POST', {name: name.trim(), filters: {q: query, tag: tagFilter}});
      setStatus('Saved list "' + name.trim() + '".'); await loadTagsAndViews();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save the list'); }
  }

  async function deleteView(id: string) {
    try { await api('/owner/saved-views/' + id, 'DELETE'); await loadTagsAndViews(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not delete the list'); }
  }

  async function load(search: string) {
    try {
      const data = await api('/owner/contacts?limit=100&q=' + encodeURIComponent(search) + '&tag=' + encodeURIComponent(tagFilter) + (cfKey && cfValue ? '&cf_key=' + encodeURIComponent(cfKey) + '&cf_value=' + encodeURIComponent(cfValue) : '')) as {contacts: Contact[]};
      setContacts(data.contacts || []);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load contacts'); }
  }
  const onLoadEffect3 = useEffectEvent(() => { load(query); });
  useEffect(() => onLoadEffect3(), [token, query, tagFilter, cfKey, cfValue]);
  const onSyncEffect4 = useEffectEvent(() => {
    api('/owner/team').then((data) => setTeam(((data as {members?: {id: string; email: string}[]}).members || [])))
      .catch(() => setTeam([]));
    api('/owner/companies').then((data) => setCompanyList(data as {id: string; name: string}[]))
      .catch(() => setCompanyList([]));
  });
  useEffect(() => onSyncEffect4(), [token]);

  async function setAssignee(userId: string) {
    if (!selected) return;
    try {
      await api('/owner/contacts/' + encodeURIComponent(selected.case_key) + '/assignee', 'PUT',
                {user_id: userId || null});
      // Keep the card in step with what was just saved: reloading the list alone left the
      // picker showing "Nobody yet" straight after assigning someone.
      setSelected({...selected, assigned_to: userId || undefined} as ContactDetail);
      setStatus(userId ? 'Saved. That person now owns this account.' : 'Saved. Nobody owns this account now.');
      await load(query);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save the owner'); }
  }

  async function bulkAssign() {
    if (!picked.length) { setStatus('Tick the people you want to assign first.'); return; }
    try {
      const result = await api('/owner/contacts/bulk-assign', 'POST',
                                {case_keys: picked, user_id: bulkOwner || null}) as {updated: number};
      setStatus('Assigned ' + result.updated + ' ' + (result.updated === 1 ? 'person' : 'people') + '.');
      setPicked([]);
      await load(query);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not assign those people'); }
  }

  async function setCompany(companyId: string) {
    if (!selected) return;
    try {
      await api('/owner/contacts/' + encodeURIComponent(selected.case_key) + '/company', 'PUT',
                {company_id: companyId || null});
      setSelected({...selected, company_id: companyId || undefined} as ContactDetail);
      setStatus(companyId ? 'Saved. They are now part of that company.' : 'Saved. They are not in a company now.');
      await load(query);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save the company'); }
  }

  async function open(contact: Contact) {
    try {
      setSelected(await api('/owner/contacts/' + encodeURIComponent(contact.case_key) + '/timeline') as ContactDetail);
      await loadAddresses(contact.case_key);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load that contact'); }
  }

  async function loadAddresses(caseKey: string) {
    try {
      const data = await api('/owner/contacts/' + encodeURIComponent(caseKey) + '/addresses') as {addresses: {id: number; kind: string; value: string; label: string; source: string}[]};
      setAddresses(data.addresses || []);
    } catch { setAddresses([]); }
  }

  async function addAddress() {
    if (!selected) return;
    if (!newValue.trim()) { setStatus('Enter the phone number or email address to add.'); return; }
    try {
      await api('/owner/contacts/' + encodeURIComponent(selected.case_key) + '/addresses', 'POST', {kind: newKind, value: newValue.trim()});
      setNewValue(''); setStatus('Added. Anything from that address now lands on this customer.');
      await loadAddresses(selected.case_key);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not add that address'); }
  }

  async function removeAddress(id: number) {
    if (!selected) return;
    try {
      await api('/owner/contacts/' + encodeURIComponent(selected.case_key) + '/addresses/' + id, 'DELETE');
      setStatus('Address removed.');
      await loadAddresses(selected.case_key);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not remove that address'); }
  }

  async function takeover(paused: boolean) {
    if (!selected) return;
    if (paused && !reason.trim()) { setStatus('Say why you are taking over before pausing the assistant.'); return; }
    try {
      await api('/owner/contacts/' + encodeURIComponent(selected.case_key) + '/takeover', 'PUT', {paused, reason});
      setStatus(paused ? 'Assistant paused for this customer.' : 'Assistant resumed.');
      await open(selected);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not change that'); }
  }

  return (
    <div>
      <p>
        One record per person, with every email, text, call, chat, quote and appointment in one
        thread — so a returning customer is recognised instead of appearing as a new enquiry.
      </p>
      <TextInput label="Search people" value={query} onChange={setQuery} />
      <div hidden={!showFields}><CustomFieldDefs token={token} onChange={setCfFields} /></div>
      <HStack gap={2} vAlign="end" style={{flexWrap: 'wrap', margin: '8px 0'}}>
        <Button label={showFields ? 'Hide custom fields' : 'Custom fields'} variant="secondary" onClick={() => setShowFields(!showFields)} />
        <label>Tag
          <select aria-label="Filter by tag" value={tagFilter} onChange={(e) => setTagFilter(e.target.value)}
                  style={{display: 'block', padding: 8, borderRadius: 6, minWidth: 160}}>
            <option value="">All people</option>
            {allTags.map((t) => <option key={t.tag} value={t.tag}>{t.tag} ({t.count})</option>)}
          </select>
        </label>
        <label>Custom field
          <select aria-label="Filter by custom field" value={cfKey} onChange={(e) => setCfKey(e.target.value)}
                  style={{display: 'block', padding: 8, borderRadius: 6, minWidth: 140}}>
            <option value="">(none)</option>
            {cfFields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
          </select>
        </label>
        {cfKey ? <TextInput label="equals" value={cfValue} onChange={setCfValue} /> : null}
        <Button label="Save this list" variant="secondary" onClick={() => void saveView()} />
        {views.map((v) => (
          <span key={v.id} style={{display: 'inline-flex', gap: 4}}>
            <Button label={v.name} variant="secondary" onClick={() => { setQuery(v.filters.q || ''); setTagFilter(v.filters.tag || ''); }} />
            <Button label={'Delete list ' + v.name} variant="secondary" onClick={() => void deleteView(v.id)} />
          </span>
        ))}
      </HStack>
      <HStack gap={2} vAlign="end" style={{flexWrap: 'wrap', margin: '8px 0'}}>
        <TextInput label="Tag for selected" value={bulkTag} onChange={setBulkTag} />
        <Button label="Add tag" variant="secondary" isDisabled={!picked.length} onClick={() => void bulkTagging(false)} />
        <Button label="Remove tag" variant="secondary" isDisabled={!picked.length} onClick={() => void bulkTagging(true)} />
      </HStack>
      <HStack gap={3} vAlign="end" style={{flexWrap: 'wrap'}}>
        <Text size="sm" color="secondary">
          {picked.length ? picked.length + ' selected' : 'Tick people to assign them in one go'}
        </Text>
        <label style={{display: 'block'}}>
          Assign to
          <select aria-label="Assign selected to" value={bulkOwner}
                  onChange={(event) => setBulkOwner(event.target.value)}
                  style={{display: 'block', padding: 8, borderRadius: 6, minWidth: 220}}>
            <option value="">Nobody (clear owner)</option>
            {team.map((person) => <option key={person.id} value={person.id}>{person.email}</option>)}
          </select>
        </label>
        <Button label="Assign selected" variant="primary" isDisabled={!picked.length}
                onClick={() => void bulkAssign()} />
      </HStack>
      <Table
        data={contacts as unknown as Record<string, unknown>[]}
        idKey="case_key"
        density="compact"
        columns={[
          {key: 'pick', header: '', width: proportional(1, {minWidth: 60}), renderCell: (row) => (
            <CheckboxInput label={'Select ' + String(row.label || 'this person')}
                           isLabelHidden value={picked.includes(String(row.case_key))}
                           onChange={() => setPicked((current) => current.includes(String(row.case_key))
                             ? current.filter((key) => key !== String(row.case_key))
                             : [...current, String(row.case_key)])} />
          )},
          {key: 'label', header: 'Customer', width: proportional(2, {minWidth: 170}), renderCell: (row) => (
            <VStack gap={1}>
              <span><strong>{String(row.label || '')}</strong>{row.company ? <span style={{opacity: 0.75}}> · {String(row.company)}</span> : null}</span>
              {Array.isArray(row.tags) && (row.tags as string[]).length ? <span>{(row.tags as string[]).map((t) => <Badge key={t} label={t} variant="info" />)}</span> : null}
              <span>
                <Badge label={row.automation_paused ? 'assistant paused' : 'assistant replying'}
                       variant={row.automation_paused ? 'warning' : 'neutral'} />
              </span>
            </VStack>
          )},
          {key: 'channels', header: 'Reach', width: proportional(1, {minWidth: 130}), renderCell: (row) => (
            <span>
              {Array.isArray(row.channels) ? (row.channels as string[]).join(', ') : 'none'}
              <span style={{opacity: 0.65}}> · {String(row.event_count || 0)} messages</span>
            </span>
          )},
          {key: 'assignee_email', header: 'Owner', width: proportional(1, {minWidth: 140}),
           renderCell: (row) => row.assignee_email ? String(row.assignee_email) : <span style={{opacity: 0.6}}>nobody</span>},
          {key: 'last_at', header: 'Last contact', width: proportional(1, {minWidth: 150}), renderCell: (row) => row.last_at ? new Date(String(row.last_at)).toLocaleString() : '—'},
          {key: 'case_key', header: '', width: proportional(1, {minWidth: 90}), renderCell: (row) => <Button label="Open" variant="secondary" onClick={() => open(row as unknown as Contact)} />},
        ] as TableColumn<Record<string, unknown>>[]}
      />
      {!contacts.length ? (
        query.trim() ? (
          <div className="c-empty"><strong>No contacts match "{query}"</strong>
            <p>Clear the search box above to see everyone.</p></div>
        ) : (
          <div className="c-empty"><strong>No contacts yet</strong><p>Every enquiry creates one automatically, and a repeat customer is merged onto the same card instead of appearing twice.</p></div>
        )
      ) : null}

      {selected ? (
        <Card>
          <Heading level={2}>{selected.label}{selected.company ? ' · ' + selected.company : ''}</Heading>
          <p>
            {selected.primary_phone ? <a href={'tel:' + selected.primary_phone}>{selected.primary_phone}</a> : 'no phone'}
            {' · '}
            {selected.primary_email ? <a href={'mailto:' + selected.primary_email}>{selected.primary_email}</a> : 'no email'}
            {' · '}{selected.event_count} events across {(selected.channels || []).join(', ') || 'no channels yet'}
          </p>
          <ContactCustom token={token} caseKey={selected.case_key} />
          <HStack gap={3} vAlign="end" style={{flexWrap: 'wrap', margin: '8px 0'}}>
            <label style={{display: 'block'}}>
              Who owns this account
              <select aria-label="Account owner" value={(selected as unknown as {assigned_to?: string}).assigned_to || ''}
                      onChange={(event) => void setAssignee(event.target.value)}
                      style={{display: 'block', padding: 8, borderRadius: 6, minWidth: 220}}>
                <option value="">Nobody yet</option>
                {team.map((person) => <option key={person.id} value={person.id}>{person.email}</option>)}
              </select>
            </label>
            <label style={{display: 'block'}}>
              Company
              <select aria-label="Company" value={(selected as unknown as {company_id?: string}).company_id || ''}
                      onChange={(event) => void setCompany(event.target.value)}
                      style={{display: 'block', padding: 8, borderRadius: 6, minWidth: 220}}>
                <option value="">No company</option>
                {companyList.map((company) => <option key={company.id} value={company.id}>{company.name}</option>)}
              </select>
            </label>
          </HStack>
          <label style={{display: 'block', margin: '8px 0'}}>
            Why (recorded in the customer's history)
            <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. rang them back myself" style={{display: 'block', padding: 8, width: '100%'}} />
          </label>
          {selected.automation_paused
            ? <Button label="Resume the assistant" variant="primary" onClick={() => takeover(false)} />
            : <Button label="Take over (pause the assistant)" variant="secondary" onClick={() => takeover(true)} />}
          <Heading level={2}>Also reachable at</Heading>
          <p style={{fontSize: 14}}>Every phone number and email that belongs to this person. Anything arriving from one of these is treated as the same customer, not a stranger.</p>
          {addresses.map((address) => (
            <div key={address.id} style={{display: 'flex', gap: 12, alignItems: 'center', borderBottom: '1px solid var(--color-border)', padding: '6px 0'}}>
              <span style={{flex: 1}}>
                {address.kind === 'phone' ? 'phone' : 'email'} · <strong>{address.value}</strong>
                {' · '}
                <span style={{opacity: 0.75}}>{
                  {phone: 'captured from a call', voice: 'captured from a call',
                   email: 'captured from an email', sms: 'captured from a text',
                   chat: 'given in a chat', owner: 'added by you',
                   import: 'from your import', backfill: 'from your existing records',
                   inbound: 'captured automatically'}[address.source] || address.source
                }</span>
              </span>
              <Button label="Remove" variant="ghost" onClick={() => removeAddress(address.id)} />
            </div>
          ))}
          {!addresses.length ? <p>No addresses recorded yet.</p> : null}
          <div style={{display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap', marginTop: 8}}>
            <label>
              Kind
              <select value={newKind} onChange={(e) => setNewKind(e.target.value)} style={{display: 'block', padding: 8}}>
                <option value="phone">phone</option>
                <option value="email">email</option>
              </select>
            </label>
            <div style={{flex: 1, minWidth: 220}}>
              <TextInput label="Another phone or email" value={newValue} onChange={setNewValue} />
            </div>
            <Button label="Add address" variant="secondary" onClick={addAddress} />
          </div>
          <Heading level={2}>Timeline</Heading>
          {selected.events.length ? selected.events.map((event, index) => (
            <p key={index} style={{borderBottom: '1px solid var(--color-border)', paddingBottom: 6}}>
              <strong>{event.channel_label || event.channel}</strong> · {event.direction} · {(event.occurred_at || '').slice(0, 16)}
              <br />{event.body}
            </p>
          )) : <p>Nothing recorded on this contact yet.</p>}
          {selected.enquiries.length ? <><Heading level={2}>Enquiries</Heading>
            {selected.enquiries.map((enquiry) => <p key={enquiry.id}>{enquiry.channel} · {enquiry.status} · {enquiry.message}</p>)}
          </> : null}
          {selected.appointments.length ? <><Heading level={2}>Appointments</Heading>
            {selected.appointments.map((appointment, index) => <p key={index}>{appointment.name || 'Appointment'} · {appointment.status} · {(appointment.starts_at || '').slice(0, 16)}</p>)}
          </> : null}
          <Button label="Close" variant="ghost" onClick={() => setSelected(null)} />
        </Card>
      ) : null}
      {<StatusLine text={status} />}
    </div>
  );
}

export {Quotes} from './Quotes';
