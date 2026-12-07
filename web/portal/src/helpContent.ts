import {TAB_GUIDES} from './TabGuideDrawer';

/** One help article. `tab` ties it to a screen (shown first on that screen, with a "Take me there" button). */
export type Article = {id: string; group: string; tab?: string; title: string; summary: string; steps: string[]; tip: string; keywords?: string};

const g = (id: string, group: string, tab: string, keywords = ''): Article => ({id, group, tab, keywords, ...TAB_GUIDES[tab]});

/** Screens added after the first guides were written. Keep one entry per screen: the help test-by-eye is "every menu item has an article". */
const NEW_SCREENS: Article[] = [
  {id: 'jobs', group: 'Sell', tab: 'jobs', title: 'Jobs', keywords: 'job work order crew assign address photos schedule done invoice',
    summary: 'The work after a quote is accepted: where it is, who is doing it, what state it is in, notes and photos, then the invoice.',
    steps: ['When a customer accepts a quote, its job appears here by itself. You can also add a job for work with no quote.', 'Press "Start job" and "Mark done" as the work moves. Open Details to keep notes and add photos.', 'When a quoted job is done, press "Send invoice". It is issued once, however many times you press.'],
    tip: 'A job without a quote cannot be invoiced from here; make a quote first.'},
  {id: 'starterpacks', group: 'Grow', tab: 'starterpacks', title: 'Starter packs', keywords: 'starter pack template snapshot industry trade plumber electrician builder cleaner dentist setup',
    summary: 'Pick your trade and we set up pipeline stage names, follow-up texts, saved replies, an enquiry form, a price list to fill in and review replies.',
    steps: ['Press "See what is in it" on your trade to read exactly what will be added.', 'Press "Use the pack". Anything you already have is left alone; nothing is sent and no contacts are added.', 'Open Products and set your prices, then switch the items on.'],
    tip: 'Price-list items start switched off at $0 so a placeholder price can never reach a customer.'},
  {id: 'agency', group: 'Grow', tab: 'agency', title: 'Agency', keywords: 'agency client sub account white label brand switch manage several businesses reseller',
    summary: 'Run several client businesses from one login: a dashboard of all of them, a switcher, and your brand on their Studio.',
    steps: ['Turn your business into an agency, then add each client business.', 'The dashboard shows enquiries, open pipeline, unanswered messages, bookings and money for every client. Press "Open" to work inside one; "Return to your agency" brings you back.', 'Save your brand name, logo and colour to show them on your clients\' Studios.'],
    tip: 'Removing a client ends your access at once; their business and data stay theirs. A custom domain is saved only: pointing it needs a domain, DNS and a certificate.'},
  {id: 'agentruns', group: 'Automate', tab: 'agentruns', title: 'AI runs', keywords: 'ai agent run research background task budget stop',
    summary: 'Give Concierge one bounded job. It works in the background, saves a step-by-step record, and stops at its time and step budget.',
    steps: ['Pick a role: General for business context and to-dos, Researcher for pages with checked quotes, Quote chaser for follow-up plans.', 'Type the job in plain words and press Start run. It cannot send messages, charge cards or delete anything.', 'Open Details to see each step and the result. Press Stop to end a run.', 'Research results list the sources whose quote Concierge checked. No verified source means the report is unverified.'],
    tip: 'An AI run is not a chat. Give it a complete job and let it finish; use Steer only to change direction mid-run.'},
  {id: 'routines', group: 'Automate', tab: 'routines', title: 'Routines', keywords: 'schedule routine recurring weekly monthly reminder timezone quiet hours',
    summary: 'Things Concierge does on a schedule in your business timezone: add a to-do or start one bounded AI run.',
    steps: ['Name the routine, choose Weekly, Monthly, Interval or One-off, and set the time.', 'Pick the action: a to-do with a title, or an AI run with a job.', 'Quiet hours move a routine to the end of the window instead of skipping it.', 'Turn a routine off or delete it at any time. The list shows the next run and the last result.'],
    tip: 'Routines create work; they do not contact customers. Pair one with a workflow when a message should go out.'},
  {id: 'workflows', group: 'Automate', tab: 'workflows', title: 'Workflows', keywords: 'automation follow up sms email task alert drip sequence',
    summary: 'Do follow-ups for you: when an enquiry arrives, a booking changes, a call is missed, a quote is accepted or a tag is added, send a text or email, add a to-do, tag the contact, or alert you.',
    steps: ['Fastest start: press your trade at the top to add a ready-made thank-you text and a review request.', 'Or build your own: name the workflow and press the button for when it starts (new enquiry, missed call, appointment booked, completed, cancelled or no-show, quote accepted, or a tag added).', 'Add up to 5 steps. Each is a text, email, to-do, alert to you, add_tag (the text is the tag), voicemail_drop (the text is a recording name), or whatsapp (the text is template|fill-in), with an optional wait in minutes.', 'Stuck? Describe it in your own words and press "Draft it for me"; check the result, then save.', 'Use {first_name} and {business} in the wording; they are filled in for each person.', 'Save. It runs from now on, not on past enquiries. Turn it off any time.'],
    tip: 'Texts and emails only go to people who agreed to be contacted, and each step runs once per person.'},
  {id: 'contracts', group: 'Sell', tab: 'contracts', title: 'Contracts', keywords: 'contract agreement e-sign signature sign document terms',
    summary: 'Write an agreement, email the signer a link, and they sign online by typing their name.',
    steps: ['Give it a title, the signer\'s name and email, and the agreement wording. {business}, {signer_name} and {date} are filled in for you.', 'Save the draft, then press "Email to signer" (or "Copy link" to send it yourself).', 'Once sent, the wording is locked. To change it, void it and make a new one.', 'When they sign you get an alert, and the list shows the date. We keep their typed name, time, device details and a fingerprint of the exact text.'],
    tip: 'Not for documents the law needs on paper or witnessed. Check with your lawyer for those.'},
  {id: 'voicemaildrops', group: 'Grow', tab: 'voicemaildrops', title: 'Voicemail drops', keywords: 'voicemail drop ringless message call recording',
    summary: 'Leave a short recorded message on someone\'s voicemail without their phone ringing for a chat.',
    steps: ['Save a recording: type what it should say. We add your business name and how to opt out for you.', 'Pick the recording, then press "Queue voicemail" next to a person who agreed to be contacted.', 'It goes out between 9am and 7pm their time, once a week at most per number. If a person answers, we hang up and play nothing.', 'You can also add it as a step in a workflow (type voicemail_drop, text = the recording name).'],
    tip: 'Calling is off until your account is switched on for it; until then drops wait in the queue. Check your local calling rules first.'},
  {id: 'a2p', group: 'Grow', tab: 'a2p', title: 'US text registration', keywords: 'a2p 10dlc sms registration us texting carrier brand campaign ein',
    summary: 'US carriers block texts from businesses that have not registered. We check your answers and make a paste-ready packet.',
    steps: ['Only needed if you text US numbers. NZ, AU and UK numbers do not need it.', 'Fill in the business details, or press "Fill the wording for me" for the sample messages and opt-in wording, then edit them to match how you really text.', 'Fix anything marked with a cross in the checklist. Carriers reject on exactly these things.', 'When everything has a tick, press Show packet, copy it into your SMS provider\'s brand and campaign forms, then press "I submitted it".', 'When the provider replies, mark it approved or rejected (with their reason) so the next try is better.'],
    tip: 'We never submit this for you and never pay any fee. Registration fees, if any, go to your provider.'},
  {id: 'giftcards', group: 'Sell', tab: 'giftcards', title: 'Gift cards', keywords: 'gift card voucher balance code',
    summary: 'Make a gift card with a code and a balance, email it, and take money off when it is used.',
    steps: ['Enter the amount, and the recipient\'s name and email if you want it emailed.', 'Press Make gift card. The code is shown in the list and emailed if you gave an email.', 'When someone uses it, press Use, enter the amount and what it was for (an invoice number is perfect). It will not go below zero.', 'Void a card that was lost or refunded. Every change is kept in a history.'],
    tip: 'This is a record only. It does not charge anyone, so take payment for the card yourself, for example with an invoice.'},
  {id: 'newsletters', group: 'Grow', tab: 'newsletters', title: 'Newsletters', keywords: 'newsletter email campaign broadcast marketing clicks stats',
    summary: 'Build an email from blocks, preview who gets it, send it, and see how many people clicked.',
    steps: ['Give it a name and a subject, then add blocks: heading, paragraph, button, picture, divider. Use {first} for their first name.', 'Press Save and preview. The preview shows the email and how many people it would reach.', 'Press Send. It goes out gradually, and you can cancel anything not yet sent.', 'Come back to see how many were sent, who clicked which button, and rough opens.'],
    tip: 'Only people who agreed to marketing emails are included, and nobody who unsubscribed. If it says sending is not switched on, ask us to turn it on for you.'},
  {id: 'whatsapp', group: 'Grow', tab: 'whatsapp', title: 'WhatsApp messages', keywords: 'whatsapp template message opt in business',
    summary: 'Start a WhatsApp conversation with a Meta-approved template, only with people who agreed to WhatsApp messages.',
    steps: ['Connect your WhatsApp Business number in Integrations first.', 'For each person, press "They agreed" and say where they agreed (a form tick, a message they sent you).', 'Type the name of one of your approved templates and any fill-ins separated by |, then press Send template.', 'It goes out between 8am and 9pm their time, at most 3 a week per person. If they reply STOP we stop immediately.', 'You can also add it as a workflow step (type whatsapp, text = template|fill-in|fill-in).'],
    tip: 'Replies inside 24 hours of their last message are free text in your Inbox. Templates are for starting a conversation. Meta may bill your WhatsApp account for conversations.'},
  {id: 'addons', group: 'Settings', tab: 'addons', title: 'Add-ons', keywords: 'addon add-on extras paid whatsapp hipaa white label domain hosting seo prospecting dedicated ip',
    summary: 'The extras other platforms charge for, and honestly where each one stands with us.',
    steps: ['Each add-on shows whether it is included, ready, partly ready or not built yet, and what is still missing.', 'Press Ask for this on one that is ready and we will contact you.', 'Nothing is charged or bought from this page. Anything that costs real money (a domain, a dedicated email address for sending, an app) is agreed with you first.'],
    tip: 'Not built yet means we will not take your money for it. We will tell you when it exists.'},
  {id: 'forms', group: 'Automate', tab: 'forms', title: 'Forms', keywords: 'form builder embed website contact enquiry capture',
    summary: 'Build a contact form, paste one line on your website, and every submission becomes an enquiry.',
    steps: ['Name the form and add fields (text, email, phone, long text, choice, checkbox, consent). Include an email or phone field.', 'A field named "Name" of type text fills the contact name.', 'Save, then use "Copy embed line" and paste it into your website where the form should appear.', 'Watch the submission count grow here; each one also shows in Enquiries.'],
    tip: 'Spam is blocked for you: a hidden trap field and a limit on how often one visitor can send.'},
  {id: 'reviews', group: 'Grow', tab: 'reviews', title: 'Reviews', keywords: 'google review reply testimonial star rating widget',
    summary: 'Keep the reviews you have received, get an AI-drafted reply to edit, and choose which show on your website.',
    steps: ['Add a review (name, stars, what they said).', 'Press the draft button for a suggested reply, edit it, then save it.', 'Tick "show on website" for the ones you want customers to see.', 'Paste the website embed line where the reviews should appear.'],
    tip: 'Nothing is posted to Google or Facebook for you. Copy the reply there yourself. In the AI replies setting you can have every new review drafted for you; reviews of 3 stars or less always alert you.'},
  {id: 'rotation', group: 'Team', tab: 'rotation', title: 'Lead rotation', keywords: 'round robin assign team share leads',
    summary: 'Hand new enquiries to your team in turn, automatically.',
    steps: ['Turn rotation on (owners only).', 'Take anyone out of the rotation who should not get new enquiries.', 'New enquiries are given to the next eligible editor or owner in turn.'],
    tip: 'Viewers and inactive people are skipped, and an enquiry that already has an owner is never changed.'},
  {id: 'calltracking', group: 'Grow', tab: 'calltracking', title: 'Call tracking', keywords: 'phone number source advert google ads flyer attribution',
    summary: 'See which advert or flyer brings calls: name each phone number you already have by where it is published.',
    steps: ['Publish each of your numbers in a different place.', 'Type the place next to each number here and save.', 'Calls and the enquiries they create are counted against the number that was dialled (last 30 days).', 'Voicemail: every message is saved with its recording, written into Enquiries as words, and sent to you. Choose email or text at the bottom of this page.'],
    tip: 'This page never buys a number. Ask us to connect another number you own.'},
  {id: 'replies', group: 'Inbox', tab: 'replies', title: 'Saved replies', keywords: 'canned snippet template answer',
    summary: 'The answers you send often, written once and ready to reuse.',
    steps: ['Add a short title and the reply text.', 'Pick it from the list when replying in Inbox.'], tip: 'Keep each reply short; you can always edit it before sending.'},
  {id: 'team', group: 'Team', tab: 'team', title: 'Team', keywords: 'invite user staff role owner editor viewer password',
    summary: 'Who can get in, and what each of them can do.',
    steps: ['Invite someone by email and choose a role: viewer (look only), editor (work with customers) or owner (everything).', 'They get a link to set a password.', 'Remove or deactivate anyone who leaves.'],
    tip: 'Give people the lowest role that lets them do their job.'},
  {id: 'yourcrm', group: 'Connect', tab: 'yourcrm', title: 'Your own CRM', keywords: 'webhook hubspot zapier export send',
    summary: 'Keep the tools you already use: Concierge can send every enquiry and booking there.',
    steps: ['Paste your CRM or automation address (a webhook).', 'Send a test, then switch it on.'], tip: 'Zapier and Make both accept webhooks.'},
  {id: 'privacy', group: 'Settings', tab: 'privacy', title: 'Privacy requests', keywords: 'delete data gdpr privacy act request access',
    summary: 'Customers asking what you hold on them, or to delete it. The legal limit is 20 working days.',
    steps: ['Open a request to see who asked and what for.', 'Export or delete their data from here.', 'Mark it done so the clock stops.'], tip: 'Reply within 20 working days even if the answer is no.'},
  {id: 'billing', group: 'Settings', tab: 'billing', title: 'Billing and invoices', keywords: 'subscription card payment tax invoice plan cancel',
    summary: 'Your Concierge subscription, your card, and every tax invoice.',
    steps: ['Check your plan and next payment date.', 'Update your card if it is about to expire.', 'Download any tax invoice.'], tip: 'Need a change to your plan? Email admin@trendibizz.com.'},
  {id: 'media', group: 'Grow', tab: 'media', title: 'Marketing media', keywords: 'photos video clips brand images upload',
    summary: 'The photos and clips worth posting, ready to reuse.',
    steps: ['Upload photos and clips of your work.', 'Set your brand colours and logo once.', 'Pick them when drafting a social post.'], tip: 'Real photos of your work beat stock images.'},
];

/** How-tos and answers that are not about one screen. */
const HOW_TO: Article[] = [
  {id: 'first-day', group: 'Getting started', title: 'Your first day, in order', keywords: 'start begin new setup onboarding launch',
    summary: 'The short path from a new account to answering real customers.',
    steps: ['Finish the Setup questions (business details and what Concierge may say).', 'Check "What Concierge knows" has your services and prices.', 'Turn on alerts so your phone buzzes for new enquiries.', 'Connect the channels you use: phone, email, text, website chat.', 'Send yourself a test enquiry, then press Launch.'],
    tip: 'The Getting started list at the top of this panel ticks itself off as each piece is real.'},
  {id: 'pause', group: 'Getting started', title: 'How do I stop Concierge replying?', keywords: 'pause stop off take over human',
    summary: 'Two ways: pause everything, or take over one customer.',
    steps: ['Pause everything: the Pause card on Home. Concierge stops answering everyone until you turn it back on.', 'One customer: reply yourself in Inbox and Concierge pauses for just that person.'], tip: 'You can hand a customer back to Concierge any time.'},
  {id: 'not-answering', group: 'Fixing things', title: 'A channel is not working', keywords: 'broken problem phone not ringing no reply error email text chat',
    summary: 'Check these in order before asking for help.',
    steps: ['Channels and permissions: is the channel authorised and switched on?', 'Is Concierge paused (Pause card on Home)?', 'Send a test from Setup; it tells you which part failed.', 'Still stuck? Use "Message us" below with the screen name and what you expected.'], tip: 'Include the customer name or time of the enquiry; it lets us find it in seconds.'},
  {id: 'install', group: 'Getting started', title: 'Put Studio on your phone', keywords: 'app install phone home screen pwa alerts notifications',
    summary: 'Studio installs like an app and buzzes your phone for new enquiries.',
    steps: ['Press "Install app" in the top bar (iPhone: Share, then Add to Home Screen).', 'Press "Enable alerts" and allow notifications.'], tip: 'Do both on the phone you carry.'},
  {id: 'consent', group: 'Fixing things', title: 'Why did a text or email not go out?', keywords: 'consent permission not sent blocked marketing',
    summary: 'We only text or email people who agreed to be contacted.',
    steps: ['Open the contact and check that they agreed to be contacted.', 'Workflows and campaigns skip anyone who did not, by design.'], tip: 'This protects you under the Unsolicited Electronic Messages Act.'},
];

const TAB_FROM_GUIDES = Object.keys(TAB_GUIDES).map((t) => g(t, 'Screens', t, ''));

/** Existing guides get a Screens group; new ones carry their own. */
export const ARTICLES: Article[] = [...HOW_TO, ...TAB_FROM_GUIDES, ...NEW_SCREENS];

export function forTab(tab: string): Article | undefined { return ARTICLES.find((a) => a.tab === tab); }

/** Plain keyword match: every word must appear in the title, keywords, summary or steps. Title hits rank first. */
export function search(query: string): Article[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const scored = ARTICLES.map((a) => {
    const title = a.title.toLowerCase();
    const body = [a.keywords || '', a.summary, ...a.steps, a.tip].join(' ').toLowerCase();
    if (!words.every((w) => title.includes(w) || body.includes(w))) return null;
    return {a, score: words.reduce((s, w) => s + (title.includes(w) ? 3 : 1), 0)};
  }).filter((x): x is {a: Article; score: number} => x !== null);
  return scored.sort((x, y) => y.score - x.score).map((x) => x.a);
}
