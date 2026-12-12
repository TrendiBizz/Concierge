import {NETWORK_BY_ID} from './socialNetworks';

export function SocialIcon({network, size = 26}: {network: string; size?: number}) {
  const entry = NETWORK_BY_ID[network];
  if (!entry) return null;
  return (
    <img
      src={'/studio/social/' + entry.file}
      alt=""
      width={size}
      height={size}
      loading="lazy"
      decoding="async"
      style={{width: size, height: size, display: 'block', flex: '0 0 auto'}}
    />
  );
}
