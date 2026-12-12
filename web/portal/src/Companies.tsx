import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Table, proportional} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {TextInput} from '@astryxdesign/core/TextInput';
import {TextArea} from '@astryxdesign/core/TextArea';
import {VStack} from '@astryxdesign/core/VStack';
import {MoreMenu} from '@astryxdesign/core/MoreMenu';
import {HStack} from '@astryxdesign/core/HStack';
import {Dialog} from '@astryxdesign/core/Dialog';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Company = {id: string; name: string; domain?: string; notes?: string; parent_id?: string | null;
  contacts: number; open_deals: number; open_value_cents: number};

function money(cents: number) {
  return (Number(cents || 0) / 100).toLocaleString('en-NZ', {style: 'currency', currency: 'NZD'});
}

/**
 * Companies, so a business-to-business enquiry is not a stranded text field on one person.
 *
 * The value shown is the open pipeline attached to the company's people, which is the number a
 * salesperson actually wants: how much is on the table with this account.
 */
export function Companies({token}: {token: string}) {
  const api = useApi(token);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [name, setName] = useState('');
  const [domain, setDomain] = useState('');
  const [notes, setNotes] = useState('');
  const [status, setStatus] = useState('');
  const [editing, setEditing] = useState<Company | null>(null);
  const [draft, setDraft] = useState({name: '', domain: '', notes: ''});

  async function load() {
    try { setCompanies(await api('/owner/companies') as Company[]); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load companies'); }
  }
  const onLoadEffect = useEffectEvent(() => { load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

  async function add() {
    if (!name.trim()) { setStatus('Give the company a name first.'); return; }
    try {
      await api('/owner/companies', 'POST', {name: name.trim(), domain: domain.trim(), notes: notes.trim()});
      setName(''); setDomain(''); setNotes('');
      setStatus('Added. You can now put people inside this company from Contacts.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not add that company'); }
  }

  function openEditor(company: Company) {
    setEditing(company);
    setDraft({name: company.name, domain: company.domain || '', notes: company.notes || ''});
  }

  async function saveEditor() {
    if (!editing) return;
    try {
      await api('/owner/companies/' + editing.id, 'PATCH',
                {name: draft.name.trim(), domain: draft.domain.trim(), notes: draft.notes.trim()});
      setStatus('Saved. Every contact at that company follows the new details.');
      setEditing(null);
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save that company'); }
  }

  async function setParent(company: Company, parentId: string) {
    try {
      await api('/owner/companies/' + company.id, 'PATCH', {parent_id: parentId || null});
      setStatus(parentId ? 'Saved. That company is now a branch of the one you chose.'
                         : 'Saved. That company stands on its own again.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save the hierarchy'); }
  }

  async function remove(company: Company) {
    try {
      await api('/owner/companies/' + company.id, 'DELETE');
      setStatus('Deleted. Its people stay, they just are not in a company any more.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not delete that company'); }
  }

  return (
    <div>
      <p>
        One row per business you deal with, with how many of your people work there and how much
        is still open with them. Put a person inside a company from their card in Contacts.
      </p>
      <Card>
        <Heading level={2}>Add a company</Heading>
        <TextInput label="Company name" value={name} onChange={setName} placeholder="Smith Plumbing" />
        <TextInput label="Website (optional)" value={domain} onChange={setDomain} placeholder="smithplumbing.co.nz" />
        <TextArea label="Notes (optional)" value={notes} onChange={setNotes} />
        <Button label="Add company" variant="primary" onClick={() => void add()} />
      </Card>

      <Heading level={2}>Your companies</Heading>
      {companies.length ? (
        <Table
          data={companies as unknown as Record<string, unknown>[]}
          idKey="id"
          density="compact"
          columns={[
            {key: 'name', header: 'Company', width: proportional(2, {minWidth: 170}),
             renderCell: (row) => (
               <VStack gap={1}>
                 <strong>{String(row.name || '')}</strong>
                 {row.domain ? <span style={{opacity: 0.65, fontSize: 12}}>{String(row.domain)}</span> : null}
               </VStack>
             )},
            {key: 'contacts', header: 'People and deals', width: proportional(2, {minWidth: 150}),
             renderCell: (row) => (
               <span>
                 {String(row.contacts ?? 0)} {Number(row.contacts) === 1 ? 'person' : 'people'}
                 <span style={{opacity: 0.7}}> · {String(row.open_deals ?? 0)} open</span>
               </span>
             )},
            {key: 'open_value_cents', header: 'Open value', width: proportional(1, {minWidth: 120}),
             renderCell: (row) => money(Number(row.open_value_cents || 0))},
            {key: 'parent_id', header: 'Part of', width: proportional(2, {minWidth: 150}),
             renderCell: (row) => (
               <select aria-label={'Parent company for ' + String(row.name || '')}
                       value={String(row.parent_id || '')}
                       onChange={(event) => void setParent(row as unknown as Company, event.target.value)}
                       style={{padding: 6, borderRadius: 6, maxWidth: 170}}>
                 <option value="">Stands alone</option>
                 {companies.filter((other) => other.id !== row.id)
                   .map((other) => <option key={other.id} value={other.id}>{other.name}</option>)}
               </select>
             )},
            {key: 'id', header: '', width: proportional(1, {minWidth: 70}),
             renderCell: (row) => (
               <HStack gap={2} vAlign="center">
                 <Button label="Open" variant="secondary"
                         onClick={() => openEditor(row as unknown as Company)} />
                 <MoreMenu label={'More actions for ' + String(row.name || 'this company')} items={[
                   {label: 'Edit these details', onClick: () => openEditor(row as unknown as Company)},
                   {label: 'Delete this company', onClick: () => void remove(row as unknown as Company)},
                 ]} />
               </HStack>
             )},
          ] as TableColumn<Record<string, unknown>>[]}
        />
      ) : (
        <p>No companies yet. Add the businesses you work with most, then put your contacts inside them.</p>
      )}
      <Dialog isOpen={Boolean(editing)} onOpenChange={(open) => { if (!open) setEditing(null); }}>
        <Heading level={2}>Edit {editing?.name || 'this company'}</Heading>
        <TextInput label="Company name" value={draft.name} onChange={(v: string) => setDraft({...draft, name: v})} />
        <TextInput label="Website" value={draft.domain} onChange={(v: string) => setDraft({...draft, domain: v})} />
        <TextArea label="Notes" value={draft.notes} onChange={(v: string) => setDraft({...draft, notes: v})} />
        <HStack gap={2}>
          <Button label="Save the changes" variant="primary" onClick={() => void saveEditor()} />
          <Button label="Cancel" variant="ghost" onClick={() => setEditing(null)} />
        </HStack>
      </Dialog>
      <StatusLine text={status} />
    </div>
  );
}
