import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {TextArea} from '@astryxdesign/core/TextArea';
import {HStack} from '@astryxdesign/core/HStack';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {Switch} from '@astryxdesign/core/Switch';
import {VStack} from '@astryxdesign/core/VStack';
import {createApi} from './api';

// The Setup assistant (Jo, 2026-12-04): a new owner is asked the questions needed to run their
// business, one screen at a time, instead of landing on an empty dashboard. Shown whenever the
// server says `needs_setup`, on any device and however the owner arrived. Each answer is saved
// on Next, so stopping halfway loses nothing; the answers come back prefilled next time.

const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;
const DAY_LABEL: Record<string, string> = {mon: 'Mon', tue: 'Tue', wed: 'Wed', thu: 'Thu', fri: 'Fri', sat: 'Sat', sun: 'Sun'};
const TRADES = ['Builder', 'Plumber', 'Electrician', 'Roofer', 'Painter', 'Landscaper', 'Cleaner',
  'Mechanic', 'Hair and beauty', 'Health clinic', 'Real estate', 'Other'];
const TONES = [
  {key: 'friendly', label: 'Friendly', persona: 'Warm, friendly and plain-spoken, like a helpful person at the front desk.',
    sample: 'Hi there, thanks for getting in touch. We can come and look at that this week. What suburb are you in?'},
  {key: 'professional', label: 'Professional', persona: 'Polite, professional and precise. Full sentences, no slang.',
    sample: 'Thank you for your enquiry. We can arrange a site visit this week. Could you confirm the address?'},
  {key: 'direct', label: 'Short and direct', persona: 'Short and direct. Answer the question first, then ask one thing.',
    sample: 'Yes, we can do that. This week works. What is the address?'},
];
const CHANNELS = [
  {key: 'phone', label: 'Phone calls', grants: ['telephone']},
  {key: 'email', label: 'Email', grants: ['email_read', 'email_send']},
  {key: 'sms', label: 'Text messages', grants: ['sms_read', 'sms_send']},
  {key: 'social', label: 'Facebook and Instagram', grants: ['social']},
];
const TIMES: Array<[string, string]> = Array.from({length: 48}, (_, i) => {
  const value = `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`;
  return [value, value];
});
const STEPS = ['Website', 'Business', 'Hours', 'Services', 'Channels', 'Bookings', 'Tone', 'Alerts', 'Review'];

type Hours = Record<string, string[][]>;

function browserZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Pacific/Auckland'; } catch { return 'Pacific/Auckland'; }
}

export function SetupAssistant({token, onDone, onLater}: {token: string; onDone: () => void; onLater: () => void}) {
  const api = createApi(token);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [note, setNote] = useState('');

  const [website, setWebsite] = useState('');
  const [noWebsite, setNoWebsite] = useState(false);
  const [name, setName] = useState('');
  const [trade, setTrade] = useState('');
  const [otherTrade, setOtherTrade] = useState('');
  const [days, setDays] = useState<string[]>(['mon', 'tue', 'wed', 'thu', 'fri']);
  const [open, setOpen] = useState('08:00');
  const [close, setClose] = useState('17:00');
  const [zone, setZone] = useState(browserZone());
  const [services, setServices] = useState('');
  const [channels, setChannels] = useState<string[]>([]);
  const [bookings, setBookings] = useState(true);
  const [slot, setSlot] = useState('60');
  const [notice, setNotice] = useState('24');
  const [ahead, setAhead] = useState('30');
  const [tone, setTone] = useState('friendly');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [morning, setMorning] = useState(true);

  useEffect(() => {
    api('/owner/onboarding').then((d) => {
      const b = (d as {business?: Record<string, unknown>}).business || {};
      if (b.site_url) setWebsite(String(b.site_url));
      if (b.name) setName(String(b.name));
      if (b.notify_email) setEmail(String(b.notify_email));
      if (b.notify_phone) setPhone(String(b.notify_phone));
      if (b.timezone) setZone(String(b.timezone));
      if (b.slot_minutes) setSlot(String(b.slot_minutes));
      const hours = b.business_hours as Hours | undefined;
      const openDays = hours ? DAYS.filter((day) => (hours[day] || []).length) : [];
      if (openDays.length) {
        setDays(openDays);
        setOpen(hours![openDays[0]][0][0]); setClose(hours![openDays[0]][0][1]);
      }
    }).catch(() => undefined);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const tradeName = trade === 'Other' ? otherTrade.trim() : trade;
  const toneChoice = TONES.find((t) => t.key === tone) || TONES[0];
  const toggle = (list: string[], set: (v: string[]) => void, key: string) =>
    set(list.includes(key) ? list.filter((k) => k !== key) : [...list, key]);

  /** Save what this screen asked. Returns false (and says why) when the answer is not usable. */
  async function save(index: number): Promise<boolean> {
    switch (STEPS[index]) {
      case 'Website': {
        if (noWebsite || !website.trim()) { setWebsite(''); return true; }
        await api('/owner/onboarding/profile', 'PATCH', {site_url: website.trim()});
        try {
          const found = await api('/owner/onboarding/brand-suggestion?website=' + encodeURIComponent(website.trim())) as {name?: string; timezone?: string};
          if (found.name && !name) setName(found.name);
          if (found.timezone) setZone(found.timezone);
        } catch { /* the suggestion is a convenience; the owner types the name next */ }
        // Reading the site takes up to a minute: start it now, it finishes while they answer.
        api('/owner/knowledge/import-website', 'POST', {})
          .then(() => setNote('Your website has been read. Concierge can now answer from it.'))
          .catch(() => setNote('We could not read your website just now. You can retry from What Concierge knows.'));
        setNote('Reading your website in the background.');
        return true;
      }
      case 'Business':
        if (!name.trim()) { setProblem('Enter your business name.'); return false; }
        if (!tradeName) { setProblem('Pick what your business does.'); return false; }
        await api('/owner/onboarding/profile', 'PATCH', {name: name.trim()});
        return true;
      case 'Hours': {
        if (!days.length) { setProblem('Pick at least one day you are open.'); return false; }
        if (open >= close) { setProblem('The closing time must be after the opening time.'); return false; }
        const hours: Hours = {};
        DAYS.forEach((day) => { hours[day] = days.includes(day) ? [[open, close]] : []; });
        await api('/owner/onboarding/profile', 'PATCH', {business_hours: hours, timezone: zone});
        return true;
      }
      case 'Services':
        if (services.trim()) await api('/owner/knowledge', 'POST', {title: 'Services and prices', text: services.trim()});
        return true;
      case 'Channels':
        for (const choice of CHANNELS.filter((c) => channels.includes(c.key))) {
          for (const channel of choice.grants) {
            await api('/owner/onboarding/authorizations', 'POST', {channel, authorized: true, acknowledgement: true});
          }
        }
        return true;
      case 'Bookings':
        await api('/owner/onboarding/profile', 'PATCH', {
          slot_minutes: Number(slot), min_notice_hours: Number(notice), max_days_ahead: Number(ahead)});
        await api('/owner/onboarding/native-booking', 'POST', {enabled: bookings, acknowledgement: bookings});
        return true;
      case 'Tone':
        await api('/owner/onboarding/profile', 'PATCH', {
          persona: `${name.trim()} is a ${tradeName.toLowerCase()} business. Tone: ${toneChoice.persona}`,
          greeting: `Hi, thanks for contacting ${name.trim()}. How can we help?`});
        return true;
      case 'Alerts':
        if (!email.trim()) { setProblem('Enter the email address where we should tell you about enquiries.'); return false; }
        await api('/owner/onboarding/profile', 'PATCH', {
          notify_email: email.trim(), daily_summary: morning, ...(phone.trim() ? {notify_phone: phone.trim()} : {})});
        return true;
      default: {
        const done = ['identity', 'alerts', ...(bookings ? ['bookings'] : [])];
        await api('/owner/onboarding/progress', 'PUT', {completed_steps: done, current_stage: 3});
        return true;
      }
    }
  }

  async function next() {
    setProblem(''); setBusy(true);
    try {
      if (await save(step)) {
        if (step === STEPS.length - 1) onDone(); else setStep(step + 1);
      }
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That did not save. Try again.');
    }
    setBusy(false);
  }

  const chip = (on: boolean, label: string, onClick: () => void) => (
    <button key={label} type="button" className="c-setup-chip" data-on={on} aria-pressed={on} onClick={onClick}>{label}</button>
  );
  const select = (label: string, value: string, set: (v: string) => void, options: Array<[string, string]>) => (
    <label className="c-setup-field"><span>{label}</span>
      <select value={value} onChange={(e) => set(e.target.value)}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );

  let body;
  switch (STEPS[step]) {
    case 'Website':
      body = <>
        <Heading level={2}>What is your website?</Heading>
        <p>Concierge reads it so it can answer your customers from your own pages.</p>
        {noWebsite ? null : <TextInput label="Website" type="url" placeholder="yourbusiness.co.nz" value={website} onChange={setWebsite} />}
        <CheckboxInput label="I do not have a website" value={noWebsite} onChange={(v: boolean) => setNoWebsite(v)} />
      </>;
      break;
    case 'Business':
      body = <>
        <Heading level={2}>Your business</Heading>
        <TextInput label="Business name" value={name} onChange={setName} placeholder="e.g. ACME Construction" />
        <p className="c-setup-label">What do you do?</p>
        <div className="c-setup-chips">{TRADES.map((t) => chip(trade === t, t, () => setTrade(t)))}</div>
        {trade === 'Other' ? <TextInput label="Your trade" value={otherTrade} onChange={setOtherTrade} /> : null}
      </>;
      break;
    case 'Hours':
      body = <>
        <Heading level={2}>When are you open?</Heading>
        <div className="c-setup-chips">{DAYS.map((d) => chip(days.includes(d), DAY_LABEL[d], () => toggle(days, setDays, d)))}</div>
        <HStack gap={3}>
          {select('Opens', open, setOpen, TIMES)}
          {select('Closes', close, setClose, TIMES)}
        </HStack>
        <TextInput label="Time zone" value={zone} onChange={setZone} />
      </>;
      break;
    case 'Services':
      body = <>
        <Heading level={2}>What do you sell, and for how much?</Heading>
        <p>One per line. Concierge only quotes prices you put here or on your website. You can skip this and add it later.</p>
        <TextArea label="Services and prices" rows={7} value={services} onChange={setServices}
          placeholder={'Call-out fee $90\nDeck build from $250 per m2\nSite visit and written quote $150'} />
      </>;
      break;
    case 'Channels':
      body = <>
        <Heading level={2}>How do customers contact you?</Heading>
        <p>Website chat is always included. Tick the others you want Concierge to look after. Nothing is switched on until it is connected and tested with you.</p>
        <div className="c-setup-chips">{CHANNELS.map((c) => chip(channels.includes(c.key), c.label, () => toggle(channels, setChannels, c.key)))}</div>
        {channels.length ? <p className="c-setup-small">By ticking these you confirm your business controls these accounts and allows Concierge to use them.</p> : null}
      </>;
      break;
    case 'Bookings':
      body = <>
        <Heading level={2}>Bookings</Heading>
        <div className="c-setup-chips">
          {chip(bookings, 'Customers can book a time', () => setBookings(true))}
          {chip(!bookings, 'No bookings, enquiries only', () => setBookings(false))}
        </div>
        {bookings ? <VStack gap={2}>
          {select('Each appointment lasts', slot, setSlot, [['30', '30 minutes'], ['60', '1 hour'], ['90', '1.5 hours'], ['120', '2 hours']])}
          {select('Book at least', notice, setNotice, [['2', '2 hours ahead'], ['24', '1 day ahead'], ['48', '2 days ahead']])}
          {select('Book at most', ahead, setAhead, [['14', '2 weeks ahead'], ['30', '1 month ahead'], ['90', '3 months ahead']])}
        </VStack> : null}
      </>;
      break;
    case 'Tone':
      body = <>
        <Heading level={2}>How should Concierge sound?</Heading>
        <div className="c-setup-chips">{TONES.map((t) => chip(tone === t.key, t.label, () => setTone(t.key)))}</div>
        <p className="c-setup-label">A customer asks: "Can you fix my deck this week?"</p>
        <blockquote className="c-setup-sample">{toneChoice.sample}</blockquote>
      </>;
      break;
    case 'Alerts':
      body = <>
        <Heading level={2}>Where should we tell you about enquiries?</Heading>
        <TextInput label="Email" type="email" value={email} onChange={setEmail} />
        <TextInput label="Mobile (optional)" value={phone} onChange={setPhone} placeholder="021 555 0140" />
        <Switch label="Email me at 7am when something needs me" value={morning} onChange={(v: boolean) => setMorning(v)} />
      </>;
      break;
    default:
      body = <>
        <Heading level={2}>Check and start</Heading>
        <dl className="c-setup-review">
          <dt>Business</dt><dd>{name} ({tradeName})</dd>
          <dt>Website</dt><dd>{website || 'None'}</dd>
          <dt>Open</dt><dd>{days.map((d) => DAY_LABEL[d]).join(', ')}, {open} to {close}</dd>
          <dt>Channels</dt><dd>{['Website chat', ...CHANNELS.filter((c) => channels.includes(c.key)).map((c) => c.label)].join(', ')}</dd>
          <dt>Bookings</dt><dd>{bookings ? `Yes, ${slot} minutes` : 'Enquiries only'}</dd>
          <dt>Tone</dt><dd>{toneChoice.label}</dd>
          <dt>Alerts</dt><dd>{email}{phone ? `, ${phone}` : ''}</dd>
        </dl>
        <p>Next: put the chat on your website and connect the channels you ticked. Your Home page lists what is left.</p>
      </>;
  }

  return (
    <div className="c-setup" role="dialog" aria-modal="true" aria-label="Set up your business">
      <div className="c-setup-card">
        <div className="c-tour-dots" aria-hidden="true">{STEPS.map((s, i) => <span key={s} data-on={i <= step} />)}</div>
        <p className="c-setup-small">Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
        <VStack gap={3}>{body}</VStack>
        {problem ? <p role="alert" className="c-setup-problem">{problem}</p> : null}
        {note ? <p className="c-setup-small" aria-live="polite">{note}</p> : null}
        <HStack gap={2}>
          {step > 0 ? <Button label="Back" variant="ghost" isDisabled={busy} onClick={() => { setProblem(''); setStep(step - 1); }} /> : null}
          <Button label={busy ? 'Saving…' : step === STEPS.length - 1 ? 'Start Concierge' : 'Next'} variant="primary" isDisabled={busy} onClick={next} />
          <Button label="Do this later" variant="ghost" isDisabled={busy} onClick={onLater} />
        </HStack>
      </div>
    </div>
  );
}
