import {useEffectEvent} from 'react';
import {useEffect, useState} from 'react';
import NumberFlow from '@number-flow/react';
import {describeFailure} from './api';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {StatusLine} from './StatusLine';
import OwnerDesk from './OwnerDesk';
import Dashboard from './Dashboard';
import {BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid} from 'recharts';

type Brand = {name: string; accent: string};
type Lead = {id: string; name?: string; email?: string; channel: string; status: string};
type Quote = {status: string; total_cents: number};
type Post = {id: string};
type Asset = {id: string};
type AutoChecks = {
  identity: boolean;
  knowledge_docs: number;
  alerts_configured: boolean;
  booking_enabled: boolean;
  calendar_connected: boolean;
  phone_configured: boolean;
  email_configured: boolean;
  sms_configured: boolean;
};

function useApi(token: string) {
  return async function api(path: string) {
    const response = await fetch(path, {headers: {Accept: 'application/json', Authorization: 'Bearer ' + token}, cache: 'no-store'});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(describeFailure(response.status, data));
    return data;
  };
}

export default function Home({token, brand, onNavigate}: {token: string; brand: Brand; onNavigate: (tab: string) => void}) {
  const api = useApi(token);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [posts, setPosts] = useState<Post[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [checks, setChecks] = useState<AutoChecks | null>(null);
  const [status, setStatus] = useState('');
  const [sample, setSample] = useState(false);

  const onSyncEffect = useEffectEvent(() => {
    Promise.all([api('/owner/crm'), api('/owner/crm/quotations'), api('/owner/social/posts'), api('/owner/media/assets')])
      .then(([crm, q, p, a]) => {
        setLeads(((crm as {leads?: Lead[]}).leads || []));
        setQuotes(q as Quote[]); setPosts(p as Post[]); setAssets(a as Asset[]);
      }).catch((e) => setStatus(e instanceof Error ? e.message : 'Could not load the dashboard'));
    // Server-verified facts, so the checklist below reflects reality rather than a browser flag.
    api('/owner/sample-data').then((d) => setSample(!!(d as {present?: boolean}).present)).catch(() => setSample(false));
    api('/owner/onboarding/progress')
      .then((d) => setChecks((d as {auto_checks?: AutoChecks}).auto_checks || null))
      .catch(() => setChecks(null));
  });
  useEffect(() => onSyncEffect(), [token]);

  const quoted = quotes.filter((quote) => ['reviewed', 'accepted'].includes(quote.status)).reduce((sum, quote) => sum + quote.total_cents, 0);
  const channels = Object.entries(leads.reduce((acc, lead) => {
    acc[lead.channel] = (acc[lead.channel] || 0) + 1;
    return acc;
  }, {} as Record<string, number>)).map(([name, count]) => ({name, count}));
  const quoteStates = ['draft', 'reviewed', 'accepted', 'declined'].map((state) => ({name: state, count: quotes.filter((quote) => quote.status === state).length}));

  // The first screen used to be zeroed stats with no instruction (Jo, 2026-12-04). These are
  // the four things that turn Concierge from installed to useful, checked against the server.
  const steps = [
    {
      done: !!checks && checks.knowledge_docs > 0,
      title: 'Tell Concierge about your business',
      body: 'Your services, prices and rules. It only answers from what you give it — one page or the website import is enough to start.',
      cta: 'Add business knowledge',
      tab: 'knowledge',
    },
    {
      done: !!checks?.alerts_configured,
      title: 'Choose where alerts go',
      body: 'The email or mobile that gets pinged when a customer needs a person.',
      cta: 'Set alerts',
      tab: 'setup',
    },
    {
      done: !!(checks?.calendar_connected || checks?.booking_enabled),
      title: 'Connect your calendar',
      body: 'So Concierge offers real times instead of promising to call back.',
      cta: 'Connect calendar',
      tab: 'bookings',
    },
    {
      done: !!(checks?.phone_configured || checks?.email_configured || checks?.sms_configured),
      title: 'Turn on the channels you use',
      body: 'Phone forwarding, email or texts — whichever your customers already contact you on.',
      cta: 'Connect channels',
      tab: 'integrations',
    },
  ];
  const firstTodo = steps.findIndex((step) => !step.done);
  const doneCount = steps.filter((step) => step.done).length;

  async function clearSample() {
    const r = await fetch('/owner/sample-data', {method: 'DELETE', headers: {Authorization: 'Bearer ' + token}});
    if (r.ok) location.reload(); else setStatus('Could not clear the sample data');
  }

  return (
    <div>
      {sample ? (
        <Card>
          <div style={{padding: 14, display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap'}}>
            <span style={{flex: 1, minWidth: 220}}><strong>You are looking at sample data.</strong> The enquiries, quotes, calls, reviews and posts here are examples so you can see Concierge when it is busy. Your real ones will appear alongside.</span>
            <Button label="Clear sample data" variant="secondary" onClick={clearSample} />
          </div>
        </Card>
      ) : null}
      {firstTodo >= 0 ? (
        <Card>
          <div style={{padding: 18}}>
            <div style={{display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', alignItems: 'baseline'}}>
              <Heading level={2}>Start here</Heading>
              <span style={{fontSize: 13, color: 'var(--color-text-secondary)'}}>{doneCount} of {steps.length} done</span>
            </div>
            <p style={{margin: '6px 0 14px', fontSize: 14, color: 'var(--color-text-secondary)'}}>
              These are the things that make Concierge useful. Do them in any order — each takes a few minutes.
            </p>
            <div style={{display: 'grid', gap: 10}}>
              {steps.map((step, index) => {
                const next = index === firstTodo;
                return (
                  <div
                    key={step.title}
                    style={{
                      display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
                      padding: '12px 14px', borderRadius: 12,
                      border: '1px solid ' + (next ? (brand.accent || 'var(--color-border)') : 'var(--color-border)'),
                      background: next ? 'color-mix(in oklab, ' + (brand.accent || '#7142d6') + ' 12%, transparent)' : 'transparent',
                      opacity: step.done ? 0.6 : 1,
                    }}
                  >
                    <div style={{
                      width: 28, height: 28, borderRadius: 999, flex: 'none',
                      display: 'grid', placeItems: 'center', fontSize: 13, fontWeight: 700,
                      background: step.done ? 'var(--color-border)' : (brand.accent || '#7142d6'),
                      color: '#101014',
                    }}>{step.done ? '✓' : index + 1}</div>
                    <div style={{flex: '1 1 280px', minWidth: 0}}>
                      <strong style={{fontSize: 15}}>{step.title}</strong>
                      <div style={{fontSize: 13.5, color: 'var(--color-text-secondary)', marginTop: 2}}>{step.body}</div>
                    </div>
                    {step.done
                      ? <span style={{fontSize: 13, color: 'var(--color-text-secondary)'}}>Done</span>
                      : <Button label={step.cta} variant={next ? 'primary' : 'secondary'} onClick={() => onNavigate(step.tab)} />}
                  </div>
                );
              })}
            </div>
          </div>
        </Card>
      ) : null}
      <OwnerDesk token={token} />
      <div className="c-kpis">
        <div className="c-kpi">
          <strong><NumberFlow value={leads.length} /></strong>
          <span>Enquiries</span>
        </div>
        <div className="c-kpi">
          <strong><NumberFlow value={quoted / 100} format={{style: 'currency', currency: 'NZD'}} /></strong>
          <span>Quoted value</span>
        </div>
        <div className="c-kpi">
          <strong><NumberFlow value={posts.length} /></strong>
          <span>Posts</span>
        </div>
        <div className="c-kpi">
          <strong><NumberFlow value={assets.length} /></strong>
          <span>Media</span>
        </div>
      </div>
      <Dashboard token={token} accent={brand.accent} onNavigate={onNavigate} />
      <div style={{display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', marginTop: 20}}>
        <Card>
          <Heading level={2}>Enquiries by channel</Heading>
          {channels.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>Nothing yet. Each channel that sends you an enquiry will appear here.</p> : null}
          <div style={{height: 240}}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={channels}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="count" fill={brand.accent || '#c8f560'} radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card>
          <Heading level={2}>Quotations by status</Heading>
          {quotes.length === 0 ? <p style={{opacity: 0.7, fontSize: 14}}>No quotes yet. The first one you save will show up here as a draft.</p> : null}
          <div style={{height: 240}}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={quoteStates}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="name" /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="count" fill={brand.accent || '#c8f560'} radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
      <Heading level={2}>Latest enquiries</Heading>
      {leads.length === 0 ? (
        <div className="c-empty">
          <strong>No enquiries yet — and that is normal on day one.</strong>
          <p>Your chat window is ready. Once it is on your site (or you share your chat page), the
            first message a customer sends appears here, with their name and number already filled in.</p>
        </div>
      ) : null}
      {leads.slice(0, 5).map((lead) => (
        <div key={lead.id} className="c-row">
          <div className="c-row-avatar">{(lead.name || lead.email || 'E').slice(0, 1).toUpperCase()}</div>
          <div className="c-row-main">
            <strong>{lead.name || lead.email || 'Enquiry'}</strong>
            <span>{lead.channel || 'chat'} · {lead.status || 'new'}</span>
          </div>
          <span className="c-row-tag">{lead.status || 'new'}</span>
        </div>
      ))}
      {<StatusLine text={status} />}
    </div>
  );
}
