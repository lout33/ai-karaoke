import {Audio} from '@remotion/media';
import {interpolate, staticFile, useVideoConfig} from 'remotion';

type AudioLayersProps = {
  instrumentalFile: string;
  vocalsFile?: string | null;
  instrumentalVolume: number;
  guideVocalVolume: number;
  speed: number;
  trimStartSec: number;
};

export const AudioLayers = ({
  instrumentalFile,
  vocalsFile,
  instrumentalVolume,
  guideVocalVolume,
  speed,
  trimStartSec,
}: AudioLayersProps) => {
  const {fps, durationInFrames} = useVideoConfig();
  const trimBeforeFrames = Math.max(0, Math.round(trimStartSec * fps));
  const fadeInEnd = Math.min(18, Math.max(1, Math.floor(durationInFrames * 0.1)));
  const fadeOutStart = Math.max(fadeInEnd + 1, durationInFrames - Math.min(30, Math.floor(durationInFrames * 0.15)));

  const buildVolume = (gain: number) => (audioFrame: number) => {
    const fadeIn = interpolate(audioFrame, [0, fadeInEnd], [0, 1], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    const fadeOut = interpolate(audioFrame, [fadeOutStart, durationInFrames], [1, 0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    return fadeIn * fadeOut * gain;
  };

  return (
    <>
      <Audio
        name="Instrumental"
        src={staticFile(instrumentalFile)}
        trimBefore={trimBeforeFrames}
        playbackRate={speed}
        preservePitch
        volume={buildVolume(instrumentalVolume)}
      />
      {vocalsFile && guideVocalVolume > 0 ? (
        <Audio
          name="Guide Vocals"
          src={staticFile(vocalsFile)}
          trimBefore={trimBeforeFrames}
          playbackRate={speed}
          preservePitch
          volume={buildVolume(guideVocalVolume)}
        />
      ) : null}
    </>
  );
};
