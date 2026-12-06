import {useEffect, useState, type ReactNode} from 'react';
import {Badge} from '@astryxdesign/core/Badge';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {TextInput} from '@astryxdesign/core/TextInput';
import {VStack} from '@astryxdesign/core/VStack';
import {createApi} from './api';
import {copyText} from './clipboard';
import {useNotify} from './Notify';
import {ExploreMore} from './ExploreMore';
import {StarterPacks} from './StarterPacks';

type Brand = {name: string; accent: string; contact: string; logo?: string | null};
type Suggestion = {
  website: string; name: string; accent: string; timezone?: string;
  contact?: {email?: string; phone?: string; line?: string};
  logo?: {data?: string; source?: string} | null;
  platform?: {kind: string; elementor?: boolean};
};

const PLATFORM_GUIDES: Record<string, string[]> = {
  wordpress: [
    'In WordPress Admin, open Appearance → Theme File Editor (or your Header/Footer plugin such as WPCode).',
    'Paste the one-line Concierge script just before the closing </body> tag.',
    'Save changes and clear any page cache, then click "Verify widget on my site" below.',
  ],
  shopify: [
    'In Shopify Admin, go to Online Store → Themes → Edit code.',
    'Open layout/theme.liquid and paste the Concierge script right before </body>.',
    'Click Save, then click "Verify widget on my site" below.',
  ],
  squarespace: [
    'In Squarespace, go to Website → Pages → Website Tools → Code Injection.',
    'Paste the Concierge script into the Footer box and click Save.',
    'Click "Verify widget on my site" below to confirm it is live.',
  ],
  wix: [
    'In Wix Dashboard, open Settings → Custom Code (under Development & Integrations).',
    'Click + Add Custom Code, paste the Concierge script, set to All Pages / Body - end, and Apply.',
    'Publish your site, then click "Verify widget on my site" below.',
  ],
  webflow: [
    'In Webflow, open Site Settings → Custom Code → Footer Code.',
    'Paste the Concierge script, save changes, and Publish to your custom domain.',
    'Click "Verify widget on my site" below to confirm.',
  ],
  other: [
    'Open your site HTML template or tag manager (Google Tag Manager works too).',
    'Paste the one-line Concierge script just before the closing </body> tag.',
    'Publish your site, then click "Verify widget on my site" below.',
  ],
};

export function OnboardingHub({
  token,
  brand,
  setBrand,
  onNavigate,
  onDone,
  phoneStep,
}: {
  token: string;
  brand: Brand;
  setBrand: (b: Brand) => void;
  onNavigate: (tab: string) => void;
  onDone: () => void;
  phoneStep: ReactNode;
}) {
  const api = createApi(token);
  const notify = useNotify();

  const [website, setWebsite] = useState('');
  const [name, setName] = useState('');
  const [contact, setContact] = useState('');
  const [accent, setAccent] = useState(brand.accent || '#7142d6');
  const [timezone, setTimezone] = useState('Pacific/Auckland');
  const [notifyEmail, setNotifyEmail] = useState('');
  const [notifyPhone, setNotifyPhone] = useState('');
  const [publicKey, setPublicKey] = useState('');
  const [slug, setSlug] = useState('');
  const [logoData, setLogoData] = useState<string | null>(null);
  const [launchedAt, setLaunchedAt] = useState<string | null>(null);

  const [platformTab, setPlatformTab] = useState('wordpress');
  const [configured, setConfigured] = useState(false);
  const [showManualSteps, setShowManualSteps] = useState(false);
  const [showPhone, setShowPhone] = useState(false);
  const [installCheck, setInstallCheck] = useState<{found: boolean; detail: string} | null>(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState<'configure' | 'save' | 'verify' | null>(null);
  const [elapsed, setElapsed] = useState(0);

  async function loadAll() {
    try {
      const [ob, prog] = await Promise.all([
        api('/owner/onboarding') as Promise<{business?: Record<string, unknown>; brand?: Record<string, unknown>}>,
        api('/owner/onboarding/progress') as Promise<{launched_at?: string | null}>,
      ]);
      const b = ob.business || {};
      const br = ob.brand || {};
      setWebsite(String(b.site_url || b.website || ''));
      setName(String(br.name || b.name || ''));
      setContact(String(br.contact || ''));
      setAccent(String(br.accent || brand.accent || '#7142d6'));
      setTimezone(String(b.timezone || 'Pacific/Auckland'));
      setNotifyEmail(String(b.notify_email || b.owner_notify_email || ''));
      setNotifyPhone(String(b.notify_phone || b.owner_notify_phone || ''));
      setPublicKey(String(b.public_key || ''));
      setSlug(String(b.slug || ''));
      setLogoData(typeof br.logo === 'string' ? br.logo : null);
      setLaunchedAt(prog.launched_at || null);
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Could not load setup');
    }
  }

  useEffect(() => { void loadAll(); }, [token]);

  // A counter next to the spinner proves the page is alive while the scan runs, not frozen.
  useEffect(() => {
    if (busy !== 'configure') { setElapsed(0); return; }
    const timer = setInterval(() => setElapsed((seconds) => seconds + 1), 1000);
    return () => clearInterval(timer);
  }, [busy]);

  async function autoConfigure() {
    if (!website.trim()) { setStatus('Enter your website URL first.'); return; }
    setBusy('configure'); setStatus('Scanning your website and configuring Concierge… this can take up to a minute. Keep this tab open.');
    try {
      const found = await api('/owner/onboarding/brand-suggestion?website=' + encodeURIComponent(website.trim())) as Suggestion;
      const nextName = found.name || name;
      const nextAccent = found.accent || accent;
      const nextContact = found.contact?.line || contact;
      const nextEmail = found.contact?.email || notifyEmail;
      const nextPhone = found.contact?.phone || notifyPhone;
      const nextTz = found.timezone || timezone;
      const nextLogo = found.logo?.data || logoData;
      if (found.website) setWebsite(found.website);
      if (nextName) setName(nextName);
      if (nextAccent) setAccent(nextAccent);
      if (nextContact) setContact(nextContact);
      if (nextEmail) setNotifyEmail(nextEmail);
      if (nextPhone) setNotifyPhone(nextPhone);
      if (nextTz) setTimezone(nextTz);
      if (nextLogo) setLogoData(nextLogo);
      if (found.platform?.kind && PLATFORM_GUIDES[found.platform.kind]) setPlatformTab(found.platform.kind);

      await api('/owner/onboarding/profile', 'PATCH', {
        ...(nextName.trim() ? {name: nextName.trim()} : {}),
        site_url: (found.website || website).trim(),
        timezone: nextTz,
        ...(nextEmail.trim() ? {notify_email: nextEmail.trim()} : {}),
        ...(nextPhone.trim() ? {notify_phone: nextPhone.trim()} : {}),
      });
      await api('/owner/media/brand', 'PUT', {
        name: nextName.trim() || brand.name,
        accent: nextAccent,
        contact: nextContact.trim(),
        ...(nextLogo ? {logo: nextLogo} : {}),
      });
      // The importer reads the tenant's own site_url, so it must run after the PATCH above.
      await api('/owner/knowledge/import-website', 'POST', {}).catch(() => undefined);
      setBrand({name: nextName.trim() || brand.name, accent: nextAccent, contact: nextContact.trim(), logo: nextLogo});
      setConfigured(true);
      setStatus('Your Concierge has been auto-configured from your website. Review the basics below and click Save & Launch.');
      notify('Auto-configured from your website.');
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Could not scan website');
    }
    setBusy(null);
  }

  async function saveAndLaunch() {
    if (!name.trim()) { setStatus('Enter your business name first.'); return; }
    setBusy('save'); setStatus('Saving your setup…');
    try {
      await api('/owner/onboarding/profile', 'PATCH', {
        name: name.trim(),
        // Never blank a stored website: an empty box means "not typed here", not "remove it".
        ...(website.trim() ? {site_url: website.trim()} : {}),
        timezone,
        ...(notifyEmail.trim() ? {notify_email: notifyEmail.trim()} : {}),
        ...(notifyPhone.trim() ? {notify_phone: notifyPhone.trim()} : {}),
      });
      await api('/owner/media/brand', 'PUT', {
        name: name.trim() || brand.name,
        accent,
        contact: contact.trim(),
        ...(logoData ? {logo: logoData} : {}),
      });
      try {
        await api('/owner/onboarding/progress', 'PUT', {
          completed_steps: ['identity', 'alerts', 'widget', 'bookings', 'phone', 'channels', 'launch'],
          current_stage: 7,
          launched: true,
        });
      } catch (e) {
        // The server refuses to go live until it has something to answer from (409 names what is missing).
        // Everything else is already saved, so say what is left instead of showing a failure.
        const why = e instanceof Error ? e.message : '';
        if (!/^Before you launch/.test(why)) throw e;
        setBusy(null); setStatus('Saved. ' + why + ' Then come back and press Save & Launch.');
        return;
      }
      setBrand({name: name.trim() || brand.name, accent, contact: contact.trim(), logo: logoData});
      setLaunchedAt(new Date().toISOString());
      setStatus('Saved and launched! You can adjust any setting anytime from the menu.');
      notify('Concierge is live!');
      onDone();
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Could not save settings');
    }
    setBusy(null);
  }

  async function verifyWidget() {
    if (!website.trim()) { setStatus('Enter your website URL above first.'); return; }
    setBusy('verify'); setStatus('Checking your live website for the Concierge script…');
    try {
      const res = await api('/owner/onboarding/install-check?website=' + encodeURIComponent(website.trim())) as {found: boolean; detail: string};
      setInstallCheck(res);
      setStatus(res.found ? 'Widget verified live on your site!' : res.detail);
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Could not check your site');
    }
    setBusy(null);
  }

  const snippet = publicKey ? `<script src="https://chat.trendibizz.com/widget.js" data-key="${publicKey}" defer></script>` : '';
  const primaryBtn = (bg: string) => ({
    background: bg,
    color: '#ffffff',
    border: 'none',
    borderRadius: 8,
    padding: '10px 18px',
    fontWeight: 600,
    fontSize: 14,
    cursor: busy ? 'wait' : 'pointer',
    whiteSpace: 'nowrap' as const,
  });
  const secondaryBtn = {
    background: 'rgba(255,255,255,0.08)',
    color: '#f8fafc',
    border: '1px solid rgba(255,255,255,0.22)',
    borderRadius: 8,
    padding: '8px 14px',
    fontWeight: 500,
    fontSize: 13.5,
    cursor: busy ? 'wait' : 'pointer',
    whiteSpace: 'nowrap' as const,
  };

  return (
    <VStack gap={4}>
      <Card>
        <VStack gap={3} style={{padding: 18}}>
          <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap'}}>
            <div>
              <Heading level={2}>Quick Setup</Heading>
              <p style={{margin: '4px 0 0', fontSize: 14, opacity: 0.85}}>
                Enter your website and click <strong>Auto-configure my Concierge →</strong>. You can tweak any setting anytime.
              </p>
            </div>
            {launchedAt ? <Badge label="Live ✓" variant="success" /> : <Badge label="Ready to launch" variant="info" />}
          </HStack>

          {status ? (
            <div role="status" style={{padding: '10px 12px', borderRadius: 8, background: 'rgba(59, 130, 246, 0.14)', border: '1px solid rgba(59, 130, 246, 0.35)', fontSize: 14}}>
              {status}
            </div>
          ) : null}

          <HStack gap={2} style={{alignItems: 'flex-end', flexWrap: 'wrap'}}>
            <div style={{flex: 1, minWidth: 260}}>
              <TextInput label="1. Your website URL" value={website} onChange={setWebsite} placeholder="https://yourbusiness.co.nz" />
            </div>
            <button type="button" disabled={busy !== null} aria-busy={busy === 'configure'} style={primaryBtn(configured ? '#334155' : '#2563eb')} onClick={() => void autoConfigure()}>
              {busy === 'configure' ? <><span className="c-spinner" aria-hidden="true" />Configuring…{elapsed > 0 ? ` ${elapsed}s` : ''}</> : 'Auto-configure my Concierge →'}
            </button>
          </HStack>

          <div style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))'}}>
            <TextInput label="Business name" value={name} onChange={setName} placeholder="e.g. ACME Construction" />
            <TextInput label="Alert email" value={notifyEmail} onChange={setNotifyEmail} placeholder="you@yourbusiness.co.nz" />
            <TextInput label="Alert mobile (optional)" value={notifyPhone} onChange={setNotifyPhone} placeholder="+64 21 555 0140" />
          </div>

          <HStack gap={2} style={{alignItems: 'center', flexWrap: 'wrap', marginTop: 4}}>
            <button type="button" disabled={busy !== null} aria-busy={busy === 'save'} style={primaryBtn(configured ? '#16a34a' : '#2563eb')} onClick={() => void saveAndLaunch()}>
              {busy === 'save' ? <><span className="c-spinner" aria-hidden="true" />Saving…</> : 'Save & Launch Concierge →'}
            </button>
            {slug ? <a href={`https://chat.trendibizz.com/demo/${slug}`} target="_blank" rel="noopener noreferrer" style={{display: 'inline-flex', alignItems: 'center', padding: '8px 12px', fontSize: 14, color: '#93c5fd'}}>Preview your live chat ↗</a> : null}
          </HStack>
        </VStack>
      </Card>

      <StarterPacks token={token} />

      <ExploreMore token={token} onOpen={onNavigate} />

      <Card>
        <VStack gap={3} style={{padding: 18}}>
          <Heading level={2}>Add chat to your website</Heading>
          <p style={{margin: 0, fontSize: 14, opacity: 0.85}}>
            Paste the ready-made instructions into your own AI assistant (ChatGPT, Claude, Cursor, etc.), send them to your web developer, or add the 1-line script yourself.
          </p>
          {snippet ? (
            <div style={{padding: 12, borderRadius: 8, background: 'var(--color-surface-subtle, rgba(128,128,128,0.12))', fontFamily: 'monospace', fontSize: 13, wordBreak: 'break-all'}}>
              {snippet}
            </div>
          ) : null}
          <HStack gap={2} style={{flexWrap: 'wrap'}}>
            {snippet ? <button type="button" style={primaryBtn('#2563eb')} onClick={() => void copyText(snippet).then(() => { setStatus('Widget script copied.'); notify('Widget script copied.'); })}>Copy 1-line script</button> : null}
            {snippet ? (
              <button
                type="button"
                style={secondaryBtn}
                onClick={() => {
                  const aiPrompt = [
                    'Please add the Trendi Concierge chat widget to my website.',
                    '',
                    '1. Paste this exact script tag just before the closing </body> tag in the main site layout/footer so it loads on every page:',
                    snippet,
                    '',
                    '2. Do not modify any other scripts, styles, or page content.',
                    '3. Save, publish/deploy, and clear any page cache so the live site serves the script.',
                  ].join('\n');
                  void copyText(aiPrompt).then(() => {
                    setStatus('AI / developer instructions copied.');
                    notify('AI / developer instructions copied.');
                  });
                }}
              >
                Copy instructions for your AI or developer
              </button>
            ) : null}
            <button type="button" disabled={busy !== null} aria-busy={busy === 'verify'} style={secondaryBtn} onClick={() => void verifyWidget()}>
              {busy === 'verify' ? <><span className="c-spinner" aria-hidden="true" />Checking…</> : 'Verify widget on my site'}
            </button>
            <button type="button" style={secondaryBtn} onClick={() => setShowManualSteps((v) => !v)}>
              {showManualSteps ? 'Hide step-by-step guide' : 'Edit my site myself (step by step)'}
            </button>
          </HStack>
          {installCheck ? (
            <Badge label={installCheck.found ? 'Live widget detected ✓' : installCheck.detail} variant={installCheck.found ? 'success' : 'warning'} />
          ) : null}
          {showManualSteps ? (
            <div style={{borderTop: '1px solid var(--color-border)', paddingTop: 12}}>
              <HStack gap={1} style={{flexWrap: 'wrap', marginBottom: 8}}>
                {Object.keys(PLATFORM_GUIDES).map((key) => (
                  <Button
                    key={key}
                    label={key === 'other' ? 'Custom HTML / GTM' : key.charAt(0).toUpperCase() + key.slice(1)}
                    variant={platformTab === key ? 'primary' : 'ghost'}
                    onClick={() => setPlatformTab(key)}
                  />
                ))}
              </HStack>
              <ol style={{margin: 0, paddingLeft: 20, lineHeight: 1.65}}>
                {(PLATFORM_GUIDES[platformTab] || PLATFORM_GUIDES.other).map((step, i) => <li key={i}>{step}</li>)}
              </ol>
            </div>
          ) : null}
        </VStack>
      </Card>

      <Card>
        <VStack gap={2} style={{padding: 18}}>
          <Heading level={2}>Optional settings (change anytime)</Heading>
          <p style={{margin: 0, fontSize: 14, opacity: 0.85}}>
            Your Concierge works straight away. Connect any of these whenever you want:
          </p>
          <HStack gap={2} style={{flexWrap: 'wrap'}}>
            <Button label="Bookings & Calendar" variant="secondary" onClick={() => onNavigate('bookings')} />
            <Button label="What Concierge knows" variant="secondary" onClick={() => onNavigate('knowledge')} />
            <Button label="Integrations (Email, Xero, CRM)" variant="secondary" onClick={() => onNavigate('integrations')} />
            <Button label="Social accounts" variant="secondary" onClick={() => onNavigate('social')} />
            <Button label={showPhone ? 'Hide Phone forwarding' : 'Phone forwarding'} variant="secondary" onClick={() => setShowPhone((v) => !v)} />
          </HStack>
          {showPhone ? <div style={{marginTop: 12}}>{phoneStep}</div> : null}
        </VStack>
      </Card>
    </VStack>
  );
}
