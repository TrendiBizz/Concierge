import {useEffect, useState} from 'react';
import {Drawer} from 'vaul';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {Badge} from '@astryxdesign/core/Badge';
import {HStack} from '@astryxdesign/core/HStack';
import {VStack} from '@astryxdesign/core/VStack';

import {TAB_GUIDES, type GuideEntry} from './tabGuides';

const DEFAULT_GUIDE: GuideEntry = {
  title: 'Concierge Studio Guide',
  summary: 'Everything in Concierge works together: enquiries from every channel land in one CRM with full history and controls.',
  steps: [
    'Use the 7-Stage Onboarding Hub in Setup to walk through every feature piece by piece.',
    'Every automated channel has explicit permissions and an instant pause switch.',
    'Open the full online walkthrough anytime at trendibizz.com/guide.',
  ],
  tip: 'Need hands-on help? Email admin@trendibizz.com and we will set up any channel with you.',
};

const TAB_STAGE_VIDEO: Record<string, {stage: number; secs: number}> = {
  setup: {stage: 1, secs: 36},
  knowledge: {stage: 1, secs: 36},
  texts: {stage: 2, secs: 38},
  crm: {stage: 2, secs: 38},
  bookings: {stage: 4, secs: 28},
  permissions: {stage: 5, secs: 39},
  integrations: {stage: 6, secs: 28},
  home: {stage: 7, secs: 38},
};

export function TabGuideDrawer({
  tab,
  onOpenOnboarding,
}: {
  tab: string;
  onOpenOnboarding: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 760px)').matches
  );
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(max-width: 760px)');
    const onChange = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  const guide = TAB_GUIDES[tab] || DEFAULT_GUIDE;
  const stageVideo = TAB_STAGE_VIDEO[tab];

  return (
    <Drawer.Root open={open} onOpenChange={setOpen} direction={isMobile ? 'bottom' : 'right'}>
      <Drawer.Trigger asChild>
        <Button label="Guide" variant="secondary" onClick={() => setOpen(true)} />
      </Drawer.Trigger>
      <Drawer.Portal>
        <Drawer.Overlay className="c-drawer-overlay" />
        <Drawer.Content
          aria-label="Screen guide"
          className={isMobile ? 'c-drawer-content c-drawer-bottom' : 'c-drawer-content c-drawer-right'}
        >
          {isMobile ? <div className="c-drawer-handle" aria-hidden="true" /> : null}
          <VStack gap={4}>
            <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center'}}>
              <Badge label="HOW THIS WORKS" variant="info" />
              <Button label="Close" variant="ghost" onClick={() => setOpen(false)} />
            </HStack>
            <Drawer.Title asChild>
              <Heading level={2}>{guide.title}</Heading>
            </Drawer.Title>
            <Drawer.Description style={{margin: 0, lineHeight: 1.55}}>
              {guide.summary}
            </Drawer.Description>
            <Card>
              <VStack gap={2} style={{padding: 12}}>
                <strong>Step-by-step</strong>
                <ol style={{margin: 0, paddingLeft: 20, lineHeight: 1.6}}>
                  {guide.steps.map((s, i) => (
                    <li key={i} style={{marginBottom: 6}}>{s}</li>
                  ))}
                </ol>
              </VStack>
            </Card>
            <p style={{margin: 0, fontSize: 13, opacity: 0.85}}>
              <strong>Tip:</strong> {guide.tip}
            </p>
            <HStack gap={2} style={{flexWrap: 'wrap', marginTop: 8}}>
              <Button
                label="Open 7-Stage Onboarding Hub"
                variant="primary"
                onClick={() => {
                  setOpen(false);
                  onOpenOnboarding();
                }}
              />
              {stageVideo ? (
                <a
                  href={`https://trendibizz.com/help#stage-${stageVideo.stage}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{display: 'inline-flex', alignItems: 'center', padding: '8px 12px', fontSize: 14, fontWeight: 600}}
                >
                  Watch Stage {stageVideo.stage} video ({stageVideo.secs}s) ↗
                </a>
              ) : null}
              <a
                href="https://trendibizz.com/guide"
                target="_blank"
                rel="noopener noreferrer"
                style={{display: 'inline-flex', alignItems: 'center', padding: '8px 12px', fontSize: 14}}
              >
                Full walkthrough &amp; video ↗
              </a>
            </HStack>
          </VStack>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
