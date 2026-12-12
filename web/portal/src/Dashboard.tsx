import {useEffectEvent} from 'react';
import React from 'react';
import {useEffect, useState} from 'react';
import NumberFlow from '@number-flow/react';
import {StatusLine} from './StatusLine';
import {Card} from '@astryxdesign/core/Card';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {Heading} from '@astryxdesign/core/Heading';
import {BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Cell} from 'recharts';

// Widget set follows GoHighLevel's default dashboard (opportunity status/value, won/lost, conversion,
// stage distribution, lead source, appointments by status, calls, conversations, tasks, revenue, reviews).
type Cmp = {enquiries: number; won: number; lost: number; won_value_cents: number; conversion_rate: number; calls_answered: number; appointments_completed: number; invoiced_cents: number; paid_cents: number};
type Layout = {id: string; visible: boolean};
type Catalogue = {id: string; label: string; kind: string};
type D = {
  current: Cmp; previous: Cmp; range: {from: string; to: string; compare: string; compare_from: string; compare_to: string};
  opportunities: {total: number; previous_total: number; open: number; open_value_cents: number; won: number; won_value_cents: number;
    previous_won_value_cents: number; lost: number; lost_value_cents: number; conversion_rate: number; avg_sales_days: number;
    stages: {stage: string; count: number; value_cents: number}[]; lost_reasons: {reason: string; n: number}[]; sources: {channel: string; n: number; won: number}[]};
  appointments: {by_status: Record<string, number>; upcoming_7d: number; no_show_rate: number};
  calls: {answered: number; missed: number; avg_minutes: number; texted_back: number};
  conversations: {unanswered: number};
  tasks: {open: number; overdue: number};
  money: {invoiced_cents: number; paid_cents: number; invoices: number; overdue_invoices: number; trend: {week: string; cents: number}[]};
  reputation: {reviews: number; avg_rating: number; awaiting_reply: number; csat: number};
};
const nzd = (c: number) => ({value: c / 100, format: {style: 'currency', currency: 'NZD', maximumFractionDigits: 0} as const});
const COLOURS = ['#22d3ee', '#fbbf24', '#a78bfa', '#34d399', '#f87171'];

function Tile({label, children, sub, onClick}: {label: string; children: React.ReactNode; sub?: string; onClick?: () => void}) {
  return (
    <div className="c-kpi" onClick={onClick} style={onClick ? {cursor: 'pointer'} : undefined}>
      <strong>{children}</strong><span>{label}</span>{sub ? <small style={{opacity: 0.7}}>{sub}</small> : null}
    </div>
  );
}
function trend(now: number, before: number) {
  if (!before) return now ? 'new this period' : '';
  const p = Math.round(((now - before) / before) * 100);
  return (p >= 0 ? '▲ ' : '▼ ') + Math.abs(p) + '% vs previous period';
}

export default function Dashboard({token, accent, onNavigate}: {token: string; accent: string; onNavigate: (tab: string) => void}) {
  const [d, setD] = useState<D | null>(null);
  const [days, setDays] = useState(30);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [compare, setCompare] = useState('previous');
  const [layout, setLayout] = useState<Layout[]>([]);
  const [catalogue, setCatalogue] = useState<Catalogue[]>([]);
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState('');
  const auth = {Authorization: 'Bearer ' + token};
  const custom = Boolean(from && to);
  const onSyncEffect = useEffectEvent(() => {
    const q = custom ? `date_from=${from}&date_to=${to}&compare=${compare}` : `days=${days}&compare=${compare}`;
    fetch('/owner/dashboard?' + q, {headers: auth, cache: 'no-store'})
      .then(async (r) => { if (r.ok) { setNote(''); return r.json(); } setNote((await r.json().catch(() => ({detail: ''}))).detail || 'That range did not work'); return null; })
      .then((x) => { if (x) setD(x); }).catch(() => setD(null));
  });
  useEffect(() => onSyncEffect(), [token, days, from, to, compare]);
  const onSyncEffect2 = useEffectEvent(() => {
    fetch('/owner/dashboard/layout', {headers: auth}).then((r) => (r.ok ? r.json() : null))
      .then((x) => { if (x) { setLayout(x.widgets); setCatalogue(x.catalogue); } }).catch(() => undefined);
  });
  useEffect(() => onSyncEffect2(), [token]);
  async function saveLayout(next: Layout[]) {
    setLayout(next);
    const r = await fetch('/owner/dashboard/layout', {method: 'PUT', headers: {...auth, 'Content-Type': 'application/json'}, body: JSON.stringify({widgets: next})});
    if (r.ok) setNote(''); else setNote((await r.json().catch(() => ({detail: ''}))).detail || 'Could not save the layout');
  }
  async function resetLayout() {
    const r = await fetch('/owner/dashboard/layout', {method: 'DELETE', headers: auth});
    if (r.ok) setLayout((await r.json()).widgets);
  }
  function move(i: number, by: number) {
    const next = [...layout]; const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    void saveLayout(next);
  }
  if (!d) return null;
  const o = d.opportunities;
  const appts = ['booked', 'completed', 'no_show', 'cancelled'].map((s) => ({name: s.replace('_', ' '), count: d.appointments.by_status[s] || 0}));
  const tiles: Record<string, React.ReactNode> = {
      enquiries: (<Tile label="New enquiries" sub={trend(o.total, o.previous_total)} onClick={() => onNavigate('crm')}><NumberFlow value={o.total} /></Tile>),
      open_pipeline: (<Tile label="Open pipeline" sub={o.open + ' open deals'} onClick={() => onNavigate('pipeline')}><NumberFlow {...nzd(o.open_value_cents)} /></Tile>),
      won: (<Tile label="Won" sub={o.won + ' deals · ' + trend(o.won_value_cents, o.previous_won_value_cents)}><NumberFlow {...nzd(o.won_value_cents)} /></Tile>),
      lost: (<Tile label="Lost" sub={o.lost + ' deals'}><NumberFlow {...nzd(o.lost_value_cents)} /></Tile>),
      conversion: (<Tile label="Conversion rate" sub={'Avg ' + o.avg_sales_days + ' days to win'}><NumberFlow value={o.conversion_rate} suffix="%" /></Tile>),
      unanswered: (<Tile label="Unanswered messages" onClick={() => onNavigate('texts')}><NumberFlow value={d.conversations.unanswered} /></Tile>),
      booked_7d: (<Tile label="Booked next 7 days" sub={'No-show rate ' + d.appointments.no_show_rate + '%'} onClick={() => onNavigate('bookings')}><NumberFlow value={d.appointments.upcoming_7d} /></Tile>),
      calls: (<Tile label="Calls answered" sub={d.calls.missed + ' missed · ' + d.calls.texted_back + ' texted back'}><NumberFlow value={d.calls.answered} /></Tile>),
      todos: (<Tile label="Open to-dos" sub={d.tasks.overdue + ' overdue'}><NumberFlow value={d.tasks.open} /></Tile>),
      invoices_paid: (<Tile label="Invoices paid" sub={d.money.overdue_invoices + ' overdue of ' + d.money.invoices} onClick={() => onNavigate('invoices')}><NumberFlow {...nzd(d.money.paid_cents)} /></Tile>),
      google_rating: (<Tile label="Google rating" sub={d.reputation.reviews + ' reviews · ' + d.reputation.awaiting_reply + ' to reply'}><NumberFlow value={d.reputation.avg_rating} format={{minimumFractionDigits: 1}} /></Tile>),
      csat: (<Tile label="Customer satisfaction" sub="out of 5"><NumberFlow value={d.reputation.csat} format={{minimumFractionDigits: 1}} /></Tile>),
  };
  const charts: Record<string, React.ReactNode> = {
      chart_stages: (<Card>
            <Heading level={3}>Pipeline by stage</Heading>
            <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
              <BarChart data={o.stages}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="stage" /><YAxis allowDecimals={false} /><Tooltip />
                <Bar dataKey="count" radius={[4, 4, 0, 0]}>{o.stages.map((_, i) => <Cell key={i} fill={COLOURS[i % COLOURS.length]} />)}</Bar></BarChart>
            </ResponsiveContainer></div>
          </Card>),
      chart_appointments: (<Card>
            <Heading level={3}>Appointments by status</Heading>
            <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
              <BarChart data={appts}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="count" fill={accent || '#c8f560'} radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer></div>
          </Card>),
      chart_sources: (<Card>
            <Heading level={3}>Lead source and wins</Heading>
            <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
              <BarChart data={o.sources}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="channel" /><YAxis allowDecimals={false} /><Tooltip />
                <Bar dataKey="n" name="Enquiries" fill="#22d3ee" radius={[4, 4, 0, 0]} /><Bar dataKey="won" name="Won" fill="#34d399" radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer></div>
          </Card>),
      chart_payments: (<Card>
            <Heading level={3}>Payments received by week</Heading>
            {d.money.trend.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>Paid invoices will chart here.</p> : null}
            <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
              <BarChart data={d.money.trend.map((t) => ({week: t.week, dollars: t.cents / 100}))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" /><YAxis /><Tooltip />
                <Bar dataKey="dollars" name="NZD" fill="#fbbf24" radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer></div>
          </Card>),
      lost_reasons: (<Card>
            <Heading level={3}>Why deals were lost</Heading>
            {o.lost_reasons.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>No lost deals in this period.</p> : o.lost_reasons.map((r) => (
              <div key={r.reason} className="c-row"><strong>{r.reason}</strong><span className="c-row-tag">{r.n}</span></div>
            ))}
          </Card>),
  };
  const label = (id: string) => catalogue.find((c) => c.id === id)?.label || id;
  const shown = layout.filter((w) => w.visible);
  const tileIds = shown.filter((w) => w.id in tiles).map((w) => w.id);
  const chartIds = shown.filter((w) => w.id in charts).map((w) => w.id);
  const pct = (a: number, b: number) => (b ? `${a >= b ? '▲' : '▼'} ${Math.abs(Math.round(((a - b) / b) * 100))}%` : a ? 'new' : '–');
  const c = d.current, pv = d.previous;
  return (
    <div style={{marginTop: 20}}>
      <div style={{display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap'}}>
        <Heading level={2}>Business at a glance</Heading>
        <span style={{marginLeft: 'auto', display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center'}}>
          <select aria-label="Period" value={custom ? 'custom' : days} onChange={(e) => { if (e.target.value !== 'custom') { setFrom(''); setTo(''); setDays(Number(e.target.value)); } }}>
            <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value="custom" disabled>Custom range</option>
          </select>
          <label>From <input type="date" aria-label="From date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label>To <input type="date" aria-label="To date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
          <select aria-label="Compare with" value={compare} onChange={(e) => setCompare(e.target.value)}>
            <option value="previous">Compare: period before</option><option value="year">Compare: same dates last year</option>
          </select>
          <button type="button" onClick={() => setEditing(!editing)}>{editing ? 'Done' : 'Customise'}</button>
        </span>
      </div>
      <StatusLine text={note} />
      <p style={{opacity: 0.75, fontSize: 13}}>
        {d.range.from.slice(0, 10)} to {d.range.to.slice(0, 10)} vs {d.range.compare_from.slice(0, 10)} to {d.range.compare_to.slice(0, 10)}:
        enquiries {c.enquiries} ({pct(c.enquiries, pv.enquiries)}), won {c.won} ({pct(c.won, pv.won)}), calls answered {c.calls_answered} ({pct(c.calls_answered, pv.calls_answered)}),
        invoiced {(c.invoiced_cents / 100).toFixed(0)} ({pct(c.invoiced_cents, pv.invoiced_cents)}), paid {(c.paid_cents / 100).toFixed(0)} ({pct(c.paid_cents, pv.paid_cents)}).
      </p>
      {editing ? (
        <Card>
          <Heading level={3}>Choose and order your widgets</Heading>
          {layout.map((w, i) => (
            <div key={w.id} className="c-row" style={{display: 'flex', gap: 8, alignItems: 'center'}}>
              <div style={{flex: 1}}><CheckboxInput label={label(w.id)} value={w.visible} onChange={(checked) => void saveLayout(layout.map((x) => (x.id === w.id ? {...x, visible: checked} : x)))} /></div>
              <button type="button" aria-label={`Move ${label(w.id)} up`} onClick={() => move(i, -1)} disabled={i === 0}>↑</button>
              <button type="button" aria-label={`Move ${label(w.id)} down`} onClick={() => move(i, 1)} disabled={i === layout.length - 1}>↓</button>
            </div>
          ))}
          <button type="button" onClick={() => void resetLayout()}>Reset to default</button>
        </Card>
      ) : null}
      <div className="c-kpis" style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))'}}>
        {tileIds.map((id) => <React.Fragment key={id}>{tiles[id]}</React.Fragment>)}
      </div>
      <div style={{display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', marginTop: 16}}>
        {chartIds.map((id) => <React.Fragment key={id}>{charts[id]}</React.Fragment>)}
      </div>
    </div>
  );
}
