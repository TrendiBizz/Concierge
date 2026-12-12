import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useMemo, useState} from 'react';
import {Drawer} from 'vaul';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Badge} from '@astryxdesign/core/Badge';
import {HStack} from '@astryxdesign/core/HStack';
import {VStack} from '@astryxdesign/core/VStack';
import {TextInput} from '@astryxdesign/core/TextInput';
import {createApi} from './api';
import {ExploreMore} from './ExploreMore';
import {ARTICLES, forTab, search, type Article} from './helpContent';

type Checks = {identity?: boolean; knowledge_docs?: number; alerts_configured?: boolean; calendar_connected?: boolean; booking_enabled?: boolean;
  phone_configured?: boolean; email_configured?: boolean; sms_configured?: boolean; integrations_connected?: number};
type Progress = {launched_at?: string | null; app_installed_at?: string | null; auto_checks?: Checks};
type Item = {label: string; done: boolean; tab: string};

/** Getting-started list built from what is really connected, not from what was clicked. */
function launchpad(p: Progress): Item[] {
  const c = p.auto_checks || {};
  return [
    {label: 'Tell us about your business', done: !!c.identity, tab: 'setup'},
    {label: 'Teach Concierge your services and prices', done: (c.knowledge_docs || 0) > 0, tab: 'knowledge'},
    {label: 'Set where alerts go', done: !!c.alerts_configured, tab: 'setup'},
    {label: 'Connect a way for customers to reach you (phone, email or text)', done: !!(c.phone_configured || c.email_configured || c.sms_configured), tab: 'permissions'},
    {label: 'Let customers book', done: !!(c.booking_enabled || c.calendar_connected), tab: 'bookings'},
    {label: 'Put Studio on your phone', done: !!p.app_installed_at, tab: 'help:install'},
    {label: 'Launch Concierge', done: !!p.launched_at, tab: 'setup'},
  ];
}

export function HelpCentre({token, tab, onNavigate}: {token: string; tab: string; onNavigate: (tab: string) => void}) {
  const api = useMemo(() => createApi(token), [token]);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [article, setArticle] = useState<Article | null>(null);
  const [progress, setProgress] = useState<Progress>({});
  const [isMobile, setIsMobile] = useState(() => typeof window !== 'undefined' && window.matchMedia('(max-width: 760px)').matches);
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 760px)');
    const on = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    mq.addEventListener('change', on);
    const openIt = () => setOpen(true);
    window.addEventListener('concierge:help', openIt);
    return () => { mq.removeEventListener('change', on); window.removeEventListener('concierge:help', openIt); };
  }, []);
  useEffect(() => { // refresh the checklist each time the panel opens, and once at load for the badge
    api('/owner/onboarding/progress').then((d) => setProgress(d as Progress)).catch(() => undefined);
  }, [api, open]);
  const onSyncEffect = useEffectEvent(() => { if (open) { setArticle(null); setQuery(''); } });
  useEffect(() => scheduleLoad(onSyncEffect), [open]);

  const items = launchpad(progress);
  const done = items.filter((i) => i.done).length;
  const results = query.trim() ? search(query) : [];
  const here = forTab(tab);
  const groups = Array.from(new Set(ARTICLES.map((a) => a.group)));

  function go(target: string) {
    if (target.startsWith('help:')) { const a = ARTICLES.find((x) => x.id === target.slice(5)); if (a) setArticle(a); return; }
    setOpen(false); onNavigate(target);
  }
  const support = `mailto:admin@trendibizz.com?subject=${encodeURIComponent('Help with Studio: ' + (here?.title || tab))}&body=${encodeURIComponent('Screen: ' + (here?.title || tab) + '\nWhat I was trying to do:\n\nWhat happened:\n')}`;

  return (
    <Drawer.Root open={open} onOpenChange={setOpen} direction={isMobile ? 'bottom' : 'right'}>
      <Drawer.Trigger asChild>
        <Button label={done < items.length ? `Help (${done}/${items.length})` : 'Help'} variant="secondary" onClick={() => setOpen(true)} />
      </Drawer.Trigger>
      <Drawer.Portal>
        <Drawer.Overlay className="c-drawer-overlay" />
        <Drawer.Content aria-label="Help centre" className={isMobile ? 'c-drawer-content c-drawer-bottom' : 'c-drawer-content c-drawer-right'}>
          {isMobile ? <div className="c-drawer-handle" aria-hidden="true" /> : null}
          <VStack gap={3}>
            <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center'}}>
              <Badge label="HELP CENTRE" variant="info" />
              <Button label="Close" variant="ghost" onClick={() => setOpen(false)} />
            </HStack>
            <Drawer.Title asChild><Heading level={2}>{article ? article.title : 'How can we help?'}</Heading></Drawer.Title>
            <Drawer.Description style={{margin: 0, lineHeight: 1.5}}>{article ? article.summary : 'Search, follow the checklist, or open the guide for this screen.'}</Drawer.Description>

            {article ? (
              <VStack gap={3}>
                <Card><ol style={{margin: 0, padding: '12px 12px 12px 32px', lineHeight: 1.6}}>{article.steps.map((s, i) => <li key={i} style={{marginBottom: 6}}>{s}</li>)}</ol></Card>
                <p style={{margin: 0, fontSize: 13}}><strong>Tip:</strong> {article.tip}</p>
                <HStack gap={2} style={{flexWrap: 'wrap'}}>
                  {article.tab ? <Button label="Take me there" variant="primary" onClick={() => go(article.tab as string)} /> : null}
                  <Button label="Back to help" variant="secondary" onClick={() => setArticle(null)} />
                </HStack>
              </VStack>
            ) : (
              <VStack gap={3}>
                <TextInput label="Search help (try: invite, forms, pause, invoice)" value={query} onChange={setQuery} />
                {query.trim() ? (
                  results.length ? results.map((a) => (
                    <Button key={a.id} label={`${a.title} — ${a.group}`} variant="secondary" onClick={() => setArticle(a)} />
                  )) : <p style={{margin: 0}}>Nothing matches "{query}". Try one word, or message us below.</p>
                ) : (
                  <>
                    {done < items.length ? (
                      <Card><VStack gap={2} style={{padding: 12}}>
                        <strong>Getting started: {done} of {items.length} done</strong>
                        <div role="progressbar" aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={done} style={{height: 8, borderRadius: 4, background: 'var(--color-border, #ddd)'}}>
                          <div style={{height: 8, borderRadius: 4, width: `${(done / items.length) * 100}%`, background: 'var(--color-accent, #2563eb)'}} />
                        </div>
                        {items.map((i) => (
                          <HStack key={i.label} gap={2} style={{alignItems: 'center'}}>
                            <span aria-hidden="true">{i.done ? '✅' : '⬜'}</span>
                            <span style={{flex: 1, opacity: i.done ? 0.6 : 1}}>{i.label}</span>
                            {i.done ? null : <Button label="Do it" variant="secondary" onClick={() => go(i.tab)} />}
                          </HStack>
                        ))}
                      </VStack></Card>
                    ) : null}
                    <ExploreMore token={token} onOpen={go} />
                    {here ? <Button label={`Guide for this screen: ${here.title}`} variant="primary" onClick={() => setArticle(here)} /> : null}
                    {groups.map((grp) => (
                      <VStack key={grp} gap={1}>
                        <strong>{grp}</strong>
                        {ARTICLES.filter((a) => a.group === grp).map((a) => <Button key={a.id} label={a.title} variant="ghost" onClick={() => setArticle(a)} />)}
                      </VStack>
                    ))}
                  </>
                )}
                <Card><VStack gap={1} style={{padding: 12}}>
                  <strong>Still stuck?</strong>
                  <span>A real person reads every message.</span>
                  <a href={support} style={{fontWeight: 600}}>Message us</a>
                </VStack></Card>
              </VStack>
            )}
          </VStack>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
