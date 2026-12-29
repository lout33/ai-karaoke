import {zColor} from '@remotion/zod-types';
import {z} from 'zod';

export const FPS = 30;

export const KaraokePropsSchema = z.object({
  manifestPath: z.string(),
  layout: z.enum(['stage', 'practice']),
  aspect: z.enum(['16:9', '9:16']),
  guideVocalVolume: z.number().min(0).max(1),
  instrumentalVolume: z.number().min(0).max(1),
  speed: z.number().min(0.6).max(1.25),
  wordSweep: z.enum(['smooth', 'snap']),
  trimStartSec: z.number().min(0),
  uiLanguage: z.enum(['auto', 'en', 'es']),
  accentColor: zColor(),
  secondaryColor: zColor(),
  backgroundColor: zColor(),
  showArtist: z.boolean(),
});

export type KaraokeProps = z.infer<typeof KaraokePropsSchema>;
