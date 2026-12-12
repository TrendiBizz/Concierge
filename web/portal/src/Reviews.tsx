import {useEffectEvent} from 'react';
import {scheduleLoad} from './scheduleLoad';
import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {TextArea} from '@astryxdesign/core/TextArea';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HStack} from '@astryxdesign/core/HStack';
import {createApi as useApi} from './api';
import {StatusLine} from './StatusLine';

type Review = {id: string; reviewer_name: string; rating: number; comment: string; show_on_site: boolean; ai_draft_reply: string; reply_status: string};

/** Reviews you have received. AI drafts a reply for you to edit; nothing is posted anywhere for you. */
export function Reviews({token, publicKey}: {token: string; publicKey?: string}) {
  const api = useApi(token);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [average, setAverage] = useState<number | null>(null);
  const [author, setAuthor] = useState('');
  const [rating, setRating] = useState('5');
  const [body, setBody] = useState('');
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [status, setStatus] = useState('');
  const [mode, setMode] = useState('manual');

  async function load() {
    try {
      setMode(((await api('/owner/reviews/settings')) as {mode: string}).mode);
      const d = await api('/owner/reviews') as {reviews: Review[]};
      setReviews(d.reviews);
      setAverage(d.reviews.length ? Math.round((d.reviews.reduce((s, r) => s + r.rating, 0) / d.reviews.length) * 10) / 10 : null);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load reviews'); }
  }
  const onLoadEffect = useEffectEvent(() => { void load(); });
  useEffect(() => scheduleLoad(onLoadEffect), [token]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    try { await fn(); setStatus(ok); await load(); }
    catch (e) { setStatus(e instanceof Error ? e.message : 'That did not work'); }
  }

  async function draft(r: Review) {
    try {
      const d = await api(`/owner/reviews/${r.id}/draft-reply`, 'POST') as {ai_draft_reply: string};
      setDrafts({...drafts, [r.id]: d.ai_draft_reply});
      setStatus('Draft ready. Edit it, then save. Nothing has been posted.');
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not draft a reply'); }
  }

  return (
    <Card>
      <Heading level={2}>Reviews{average ? ` (${average}/5 average)` : ''}</Heading>
      <Text size="sm" color="secondary">
        Add reviews you have received. Tick the good ones to show on your website, and let AI draft a
        reply you can edit. Replies are saved here for you to copy to Google or Facebook; nothing is posted for you.
      </Text>
      <VStack gap={1}>
        <Text size="sm">AI replies: <b>{({manual: 'only when I ask', draft: 'draft every new review for me', auto_positive: 'draft, and approve safe 4 to 5 star replies for my website'} as Record<string, string>)[mode] || mode}</b></Text>
        <HStack gap={2} style={{flexWrap: 'wrap'}}>
          <Button label="Only when I ask" variant={mode === 'manual' ? 'primary' : undefined} onClick={() => void run(() => api('/owner/reviews/settings', 'PUT', {mode: 'manual'}), 'Updated.')} />
          <Button label="Draft every review" variant={mode === 'draft' ? 'primary' : undefined} onClick={() => void run(() => api('/owner/reviews/settings', 'PUT', {mode: 'draft'}), 'Updated.')} />
          <Button label="Also approve safe 4 to 5 star replies" variant={mode === 'auto_positive' ? 'primary' : undefined} onClick={() => void run(() => api('/owner/reviews/settings', 'PUT', {mode: 'auto_positive'}), 'Updated.')} />
          <Button label="Draft all that have none" onClick={() => void run(() => api('/owner/reviews/draft-pending', 'POST'), 'Drafts added.')} />
        </HStack>
        <Text size="sm" color="secondary">Reviews of 3 stars or less always alert you and add a to-do, whatever you choose. Replies that make offers or promises are never approved automatically, and nothing is posted to Google or Facebook.</Text>
      </VStack>
      <VStack gap={2}>
        <TextInput label="Reviewer name" value={author} onChange={setAuthor} />
        <TextInput label="Stars (1-5)" value={rating} onChange={setRating} />
        <TextArea label="What they wrote" value={body} onChange={setBody} />
        <Button label="Add review" variant="primary" onClick={() => {
          const n = Number(rating);
          if (!author.trim() || !(n >= 1 && n <= 5)) { setStatus('Needs a name and 1-5 stars.'); return; }
          void run(async () => { await api('/owner/reviews', 'POST', {author: author.trim(), rating: n, body}); setAuthor(''); setBody(''); }, 'Added.');
        }} />
      </VStack>
      {reviews.map((r) => (
        <VStack key={r.id} gap={1}>
          <Text weight="semibold">{'★'.repeat(r.rating)}{'☆'.repeat(5 - r.rating)} {r.reviewer_name}</Text>
          <Text>{r.comment}</Text>
          {r.reply_status === 'approved' && r.ai_draft_reply ? <Text size="sm" color="secondary">Your reply: {r.ai_draft_reply}</Text> : null}
          {r.id in drafts ? (
            <>
              <TextArea label="Draft reply (edit me)" value={drafts[r.id]} onChange={(v) => setDrafts({...drafts, [r.id]: v})} />
              <Button label="Save reply" onClick={() => void run(() => api(`/owner/reviews/${r.id}/reply`, 'PUT', {reply: drafts[r.id]}), 'Reply saved.')} />
            </>
          ) : null}
          <HStack gap={2}>
            <Button label="Draft a reply with AI" onClick={() => void draft(r)} />
            <Button label={r.show_on_site ? 'Hide from website' : 'Show on website'}
                    onClick={() => void run(() => api(`/owner/reviews/${r.id}/show`, 'PUT', {show: !r.show_on_site}), 'Updated.')} />
            <Button label="Delete" onClick={() => void run(() => api(`/owner/reviews/${r.id}`, 'DELETE'), 'Deleted.')} />
          </HStack>
        </VStack>
      ))}
      {publicKey ? (
        <Text size="sm" color="secondary">Website embed: {`<script src="https://trendibizz.com/reviews-widget.js" data-key="${publicKey}" defer></script>`}</Text>
      ) : null}
      <StatusLine text={status} />
    </Card>
  );
}
