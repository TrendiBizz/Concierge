import {useEffect, useMemo, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi} from './api';
import {StatusLine} from './StatusLine';

type BillingState = {licence: string; enabled: boolean; access_until: string | null; limit: number | null; used: number; status: string; grace_until: string | null; renews_on: string | null;
                     cancels_at_period_end: boolean; paused_for_billing: boolean; portal_available: boolean};
type Invoice = {id: string; number: string; plan: string; amount_cents: number; currency: string;
                status: string; issued_on: string; public_token: string};

/** One plain sentence about where the subscription stands. */
function describeBilling(state: BillingState): string {
  const date = (value: string | null) => (value ? new Date(value).toLocaleDateString() : '');
  const end = state.access_until ? new Date(state.access_until).toLocaleString() : '';
  if (state.paused_for_billing) return 'Service paused for billing. Check your payment details or contact support.';
  if (!state.enabled) return state.licence === 'pending' ? 'Awaiting activation.' :
    'Access stopped.' + (end && Date.parse(state.access_until!) <= Date.now() ? ' Access ended on ' + end + '.' : '') + ' Check billing or contact support.';
  const remaining = state.limit == null ? '' : ' ' + Math.max(0, state.limit - state.used) + ' chat or voice starts remaining.';
  const quota = state.limit != null && state.used >= state.limit ? ' Chat and voice starts are blocked until more uses are granted.' : '';
  if (['trial', 'review', 'manual'].includes(state.licence)) {
    const label = state.licence === 'trial' ? 'Trial' : state.licence === 'review' ? 'Temporary access pending review' : 'Paid access';
    return label + ' until ' + end + '.' + remaining + quota;
  }
  if (quota) return remaining + quota;
  if (state.licence === 'internal' || state.licence === 'complimentary') return 'Access is active without a card subscription.';
  switch (state.status) {
    case 'past_due': return 'Your last payment did not go through. Concierge keeps working until ' + (date(state.grace_until) || 'the grace period ends') + '. Update your card before then.';
    case 'canceled': return 'This subscription has ended.';
    case 'unpaid': return 'The subscription is unpaid.';
    case 'trialing': return 'You are on a trial' + (state.renews_on ? ' until ' + date(state.renews_on) : '') + '.';
    case 'active':
      if (state.cancels_at_period_end) return 'Your subscription is cancelled and runs until ' + (date(state.renews_on) || 'the end of this period') + '.';
      return 'Your subscription is active' + (state.renews_on ? ' and renews on ' + date(state.renews_on) : '') + '.';
    default: return 'This business is not on a card subscription (for example it is paid by bank transfer).';
  }
}

/** Billing and invoices: where the subscription stands, the Stripe portal, and every tax invoice. */
export function Billing({token}: {token: string}) {
  const api = useMemo(() => createApi(token), [token]);
  const [state, setState] = useState<BillingState | null>(null);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [status, setStatus] = useState('');

  useEffect(() => {
    (async () => {
      try {
        setState(await api('/owner/billing/status') as BillingState);
        setInvoices(await api('/owner/billing/invoices') as Invoice[]);
      } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load billing'); }
    })();
  }, [api]);

  async function openPortal(action = "portal") {
    try {
      const {url} = await api('/owner/billing/' + action, 'POST') as {url: string};
      window.location.assign(url);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not open the billing portal'); }
  }

  return (
    <VStack gap={3}>
      <Card>
        <Heading level={2}>Your subscription</Heading>
        {state ? <Text size="sm">{describeBilling(state)}</Text> : <Text size="sm" color="secondary">Loading…</Text>}
        {state && ['trial','review','pending'].includes(state.licence) && !state.portal_available &&
          <Button label="Upgrade with your owner email · US$199/month · 3-month minimum" onClick={() => void openPortal('upgrade')} />}
        {state?.portal_available
          ? <Button label="Update card, change plan or cancel" variant="primary" onClick={() => void openPortal()} />
          : <Text size="sm" color="secondary">For billing help, email admin@trendibizz.com. Never email card details.</Text>}
      </Card>
      <Card>
        <Heading level={2}>Invoices</Heading>
        {invoices.length ? (
          <VStack gap={1}>
            {invoices.map((invoice) => (
              <HStack key={invoice.id} gap={3} vAlign="center" style={{flexWrap: 'wrap'}}>
                <strong>{invoice.number}</strong>
                <Text size="sm" color="secondary">
                  {new Date(invoice.issued_on).toLocaleDateString()} · {(invoice.amount_cents / 100).toFixed(2)} {invoice.currency} · {invoice.status}
                </Text>
                <a href={'/receipt/' + invoice.public_token} target="_blank" rel="noreferrer">View</a>
              </HStack>
            ))}
          </VStack>
        ) : <Text size="sm" color="secondary">No invoices yet.</Text>}
        <StatusLine text={status} />
      </Card>
    </VStack>
  );
}
