import {useEffect, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {HStack} from '@astryxdesign/core/HStack';
import {VStack} from '@astryxdesign/core/VStack';
import {createApi} from './api';

type Item = {key: string; label: string; why: string; tab: string; done: boolean};

/** "More you can switch on": every feature beyond core setup, ticked from what the business has really used. Optional, never blocks launch. */
export function ExploreMore({token, onOpen}: {token: string; onOpen: (tab: string) => void}) {
  const [items, setItems] = useState<Item[]>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    createApi(token)('/owner/onboarding/explore').then((d) => setItems((d as {items: Item[]}).items)).catch(() => undefined);
  }, [token]);
  if (!items.length) return null;
  const done = items.filter((i) => i.done).length;
  return (
    <Card><VStack gap={2} style={{padding: 12}}>
      <HStack gap={2} style={{justifyContent: 'space-between', alignItems: 'center'}}>
        <strong>More you can switch on: {done} of {items.length} used</strong>
        <Button label={open ? 'Hide' : 'Show'} variant="ghost" onClick={() => setOpen(!open)} />
      </HStack>
      {open && items.map((i) => (
        <HStack key={i.key} gap={2} style={{alignItems: 'center'}}>
          <span aria-hidden="true">{i.done ? '✅' : '⬜'}</span>
          <span style={{flex: 1}}><strong>{i.label}</strong><br /><span style={{fontSize: 13, opacity: 0.75}}>{i.why}</span></span>
          <Button label={i.done ? 'Open' : 'Try it'} variant="secondary" onClick={() => onOpen(i.tab)} />
        </HStack>
      ))}
    </VStack></Card>
  );
}
