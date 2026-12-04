import {useEffect, useState} from 'react';
import NumberFlow from '@number-flow/react';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Cell} from 'recharts';

// Widget set follows GoHighLevel's default dashboard (opportunity status/value, won/lost, conversion,
// stage distribution, lead source, appointments by status, calls, conversations, tasks, revenue, reviews).
type D = {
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
  useEffect(() => {
    fetch('/owner/dashboard?days=' + days, {headers: {Authorization: 'Bearer ' + token}, cache: 'no-store'})
      .then((r) => (r.ok ? r.json() : null)).then(setD).catch(() => setD(null));
  }, [token, days]);
  if (!d) return null;
  const o = d.opportunities;
  const appts = ['booked', 'completed', 'no_show', 'cancelled'].map((s) => ({name: s.replace('_', ' '), count: d.appointments.by_status[s] || 0}));
  return (
    <div style={{marginTop: 20}}>
      <div style={{display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap'}}>
        <Heading level={2}>Business at a glance</Heading>
        <select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} style={{marginLeft: 'auto'}}>
          <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
        </select>
      </div>
      <div className="c-kpis" style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))'}}>
        <Tile label="New enquiries" sub={trend(o.total, o.previous_total)} onClick={() => onNavigate('crm')}><NumberFlow value={o.total} /></Tile>
        <Tile label="Open pipeline" sub={o.open + ' open deals'} onClick={() => onNavigate('pipeline')}><NumberFlow {...nzd(o.open_value_cents)} /></Tile>
        <Tile label="Won" sub={o.won + ' deals · ' + trend(o.won_value_cents, o.previous_won_value_cents)}><NumberFlow {...nzd(o.won_value_cents)} /></Tile>
        <Tile label="Lost" sub={o.lost + ' deals'}><NumberFlow {...nzd(o.lost_value_cents)} /></Tile>
        <Tile label="Conversion rate" sub={'Avg ' + o.avg_sales_days + ' days to win'}><NumberFlow value={o.conversion_rate} suffix="%" /></Tile>
        <Tile label="Unanswered messages" onClick={() => onNavigate('texts')}><NumberFlow value={d.conversations.unanswered} /></Tile>
        <Tile label="Booked next 7 days" sub={'No-show rate ' + d.appointments.no_show_rate + '%'} onClick={() => onNavigate('bookings')}><NumberFlow value={d.appointments.upcoming_7d} /></Tile>
        <Tile label="Calls answered" sub={d.calls.missed + ' missed · ' + d.calls.texted_back + ' texted back'}><NumberFlow value={d.calls.answered} /></Tile>
        <Tile label="Open to-dos" sub={d.tasks.overdue + ' overdue'}><NumberFlow value={d.tasks.open} /></Tile>
        <Tile label="Invoices paid" sub={d.money.overdue_invoices + ' overdue of ' + d.money.invoices} onClick={() => onNavigate('invoices')}><NumberFlow {...nzd(d.money.paid_cents)} /></Tile>
        <Tile label="Google rating" sub={d.reputation.reviews + ' reviews · ' + d.reputation.awaiting_reply + ' to reply'}><NumberFlow value={d.reputation.avg_rating} format={{minimumFractionDigits: 1}} /></Tile>
        <Tile label="Customer satisfaction" sub="out of 5"><NumberFlow value={d.reputation.csat} format={{minimumFractionDigits: 1}} /></Tile>
      </div>
      <div style={{display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', marginTop: 16}}>
        <Card>
          <Heading level={3}>Pipeline by stage</Heading>
          <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
            <BarChart data={o.stages}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="stage" /><YAxis allowDecimals={false} /><Tooltip />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>{o.stages.map((_, i) => <Cell key={i} fill={COLOURS[i % COLOURS.length]} />)}</Bar></BarChart>
          </ResponsiveContainer></div>
        </Card>
        <Card>
          <Heading level={3}>Appointments by status</Heading>
          <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
            <BarChart data={appts}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="count" fill={accent || '#c8f560'} radius={[4, 4, 0, 0]} /></BarChart>
          </ResponsiveContainer></div>
        </Card>
        <Card>
          <Heading level={3}>Lead source and wins</Heading>
          <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
            <BarChart data={o.sources}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="channel" /><YAxis allowDecimals={false} /><Tooltip />
              <Bar dataKey="n" name="Enquiries" fill="#22d3ee" radius={[4, 4, 0, 0]} /><Bar dataKey="won" name="Won" fill="#34d399" radius={[4, 4, 0, 0]} /></BarChart>
          </ResponsiveContainer></div>
        </Card>
        <Card>
          <Heading level={3}>Payments received by week</Heading>
          {d.money.trend.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>Paid invoices will chart here.</p> : null}
          <div style={{height: 220}}><ResponsiveContainer width="100%" height="100%">
            <BarChart data={d.money.trend.map((t) => ({week: t.week, dollars: t.cents / 100}))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" /><YAxis /><Tooltip />
              <Bar dataKey="dollars" name="NZD" fill="#fbbf24" radius={[4, 4, 0, 0]} /></BarChart>
          </ResponsiveContainer></div>
        </Card>
        <Card>
          <Heading level={3}>Why deals were lost</Heading>
          {o.lost_reasons.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>No lost deals in this period.</p> : o.lost_reasons.map((r) => (
            <div key={r.reason} className="c-row"><strong>{r.reason}</strong><span className="c-row-tag">{r.n}</span></div>
          ))}
        </Card>
      </div>
    </div>
  );
}
