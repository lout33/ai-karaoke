import {useCallback, useEffect, useState} from 'react';
import {type CalculateMetadataFunction, staticFile, useDelayRender} from 'remotion';
import {FPS, type KaraokeProps} from './schema';
import type {ActiveSongPointer, KaraokeManifest} from './types';

const DEMO_FALLBACK_PATH = 'demo/every-prompt/manifest.json';
const manifestCache = new Map<string, KaraokeManifest>();

const sanitizePath = (value: string) => value.replace(/^\/+/, '');

async function fetchJson<T>(relativePath: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(staticFile(sanitizePath(relativePath)), {signal});
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} loading ${relativePath}`);
  }
  return (await response.json()) as T;
}

export async function resolveKaraokeManifest(
  manifestPath: string,
  signal?: AbortSignal,
): Promise<KaraokeManifest> {
  const cleanPath = sanitizePath(manifestPath || 'songs/active.json');
  const cached = manifestCache.get(cleanPath);
  if (cached) {
    return cached;
  }

  let data: KaraokeManifest | ActiveSongPointer;
  try {
    data = await fetchJson<KaraokeManifest | ActiveSongPointer>(cleanPath, signal);
  } catch (err) {
    if (cleanPath !== DEMO_FALLBACK_PATH) {
      const fallback = await fetchJson<KaraokeManifest>(DEMO_FALLBACK_PATH, signal);
      manifestCache.set(cleanPath, fallback);
      manifestCache.set(DEMO_FALLBACK_PATH, fallback);
      return fallback;
    }
    throw err;
  }

  if ('manifestPath' in data && !('lyrics' in data)) {
    const resolved = await fetchJson<KaraokeManifest>(data.manifestPath, signal);
    manifestCache.set(cleanPath, resolved);
    manifestCache.set(sanitizePath(data.manifestPath), resolved);
    return resolved;
  }

  const manifest = data as KaraokeManifest;
  manifestCache.set(cleanPath, manifest);
  return manifest;
}

export const calculateKaraokeMetadata: CalculateMetadataFunction<KaraokeProps> = async ({
  props,
  abortSignal,
}) => {
  const manifest = await resolveKaraokeManifest(props.manifestPath, abortSignal);
  const effectiveSec = Math.max(3, manifest.duration - props.trimStartSec);
  const durationInFrames = Math.max(90, Math.ceil((effectiveSec / props.speed + 0.5) * FPS));
  const width = props.aspect === '9:16' ? 1080 : 1920;
  const height = props.aspect === '9:16' ? 1920 : 1080;

  return {
    width,
    height,
    fps: FPS,
    durationInFrames,
    defaultOutName: `${manifest.slug}-${props.layout}-${props.aspect === '9:16' ? 'vertical' : '16x9'}`,
  };
};

export function useKaraokeManifest(manifestPath: string): KaraokeManifest | null {
  const cleanPath = sanitizePath(manifestPath || 'songs/active.json');
  const [manifest, setManifest] = useState<KaraokeManifest | null>(
    () => manifestCache.get(cleanPath) ?? null,
  );
  const {delayRender, continueRender, cancelRender} = useDelayRender();

  const load = useCallback(async () => {
    const existing = manifestCache.get(cleanPath);
    if (existing) {
      setManifest(existing);
      return;
    }
    const handle = delayRender(`Loading karaoke manifest: ${cleanPath}`);
    try {
      const resolved = await resolveKaraokeManifest(cleanPath);
      setManifest(resolved);
      continueRender(handle);
    } catch (error) {
      cancelRender(error);
    }
  }, [cancelRender, cleanPath, continueRender, delayRender]);

  useEffect(() => {
    load();
  }, [load]);

  return manifest;
}
