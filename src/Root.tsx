import {Composition} from 'remotion';
import {KaraokeComposition} from './KaraokeComposition';
import {calculateKaraokeMetadata} from './loadManifest';
import {FPS, KaraokePropsSchema} from './schema';

export const RemotionRoot = () => {
  return (
    <>
      <Composition
        id="KaraokeStage"
        component={KaraokeComposition}
        durationInFrames={300}
        fps={FPS}
        width={1920}
        height={1080}
        schema={KaraokePropsSchema}
        calculateMetadata={calculateKaraokeMetadata}
        defaultProps={{
          manifestPath: 'songs/active.json',
          layout: 'stage',
          aspect: '16:9',
          guideVocalVolume: 0,
          instrumentalVolume: 1,
          speed: 1,
          wordSweep: 'smooth',
          trimStartSec: 0,
          uiLanguage: 'auto',
          accentColor: '#ffe36e',
          secondaryColor: '#72f3ff',
          backgroundColor: '#070911',
          showArtist: true,
        }}
      />
      <Composition
        id="KaraokePractice"
        component={KaraokeComposition}
        durationInFrames={300}
        fps={FPS}
        width={1920}
        height={1080}
        schema={KaraokePropsSchema}
        calculateMetadata={calculateKaraokeMetadata}
        defaultProps={{
          manifestPath: 'songs/active.json',
          layout: 'practice',
          aspect: '16:9',
          guideVocalVolume: 0.25,
          instrumentalVolume: 1,
          speed: 0.85,
          wordSweep: 'smooth',
          trimStartSec: 0,
          uiLanguage: 'auto',
          accentColor: '#ffe36e',
          secondaryColor: '#72f3ff',
          backgroundColor: '#070911',
          showArtist: true,
        }}
      />
      <Composition
        id="KaraokeVertical"
        component={KaraokeComposition}
        durationInFrames={300}
        fps={FPS}
        width={1080}
        height={1920}
        schema={KaraokePropsSchema}
        calculateMetadata={calculateKaraokeMetadata}
        defaultProps={{
          manifestPath: 'songs/active.json',
          layout: 'stage',
          aspect: '9:16',
          guideVocalVolume: 0,
          instrumentalVolume: 1,
          speed: 1,
          wordSweep: 'smooth',
          trimStartSec: 0,
          uiLanguage: 'auto',
          accentColor: '#ffe36e',
          secondaryColor: '#72f3ff',
          backgroundColor: '#070911',
          showArtist: true,
        }}
      />
    </>
  );
};
