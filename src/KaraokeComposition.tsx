import {AbsoluteFill} from 'remotion';
import {AudioLayers} from './AudioLayers';
import {KaraokePractice} from './KaraokePractice';
import {KaraokeStage} from './KaraokeStage';
import {useKaraokeManifest} from './loadManifest';
import type {KaraokeProps} from './schema';

export const KaraokeComposition = (props: KaraokeProps) => {
  const manifest = useKaraokeManifest(props.manifestPath);

  if (!manifest) {
    return <AbsoluteFill style={{backgroundColor: props.backgroundColor}} />;
  }

  return (
    <AbsoluteFill style={{backgroundColor: props.backgroundColor}}>
      <AudioLayers
        instrumentalFile={manifest.instrumentalFile}
        vocalsFile={manifest.vocalsFile}
        instrumentalVolume={props.instrumentalVolume}
        guideVocalVolume={props.guideVocalVolume}
        speed={props.speed}
        trimStartSec={props.trimStartSec}
      />
      {props.layout === 'practice' ? (
        <KaraokePractice manifest={manifest} props={props} />
      ) : (
        <KaraokeStage manifest={manifest} props={props} />
      )}
    </AbsoluteFill>
  );
};
