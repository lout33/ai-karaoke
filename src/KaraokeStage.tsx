import {AbsoluteFill, Interactive, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';
import {getUiCopy, resolveUiLanguage} from './i18n';
import type {KaraokeProps} from './schema';
import type {KaraokeManifest, LyricLine, LyricWord} from './types';

const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max);

const formatClock = (seconds: number) => {
  const totalSeconds = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(totalSeconds / 60);
  const remainder = totalSeconds % 60;
  return `${minutes}:${String(remainder).padStart(2, '0')}`;
};

const fontSizeForLine = (text: string, isVertical: boolean) => {
  const scale = isVertical ? 0.66 : 1;
  if (text.length <= 28) return Math.round(108 * scale);
  if (text.length <= 44) return Math.round(94 * scale);
  if (text.length <= 62) return Math.round(82 * scale);
  if (text.length <= 84) return Math.round(72 * scale);
  return Math.round(62 * scale);
};

const WordSpan = ({
  word,
  songTime,
  preview,
  wordSweep,
  accentColor,
}: {
  word: LyricWord;
  songTime: number;
  preview: boolean;
  wordSweep: 'smooth' | 'snap';
  accentColor: string;
}) => {
  const isActive = !preview && songTime >= word.start && songTime <= word.end;
  const isSung = !preview && songTime > word.end;
  const progress = clamp((songTime - word.start) / Math.max(0.02, word.end - word.start), 0, 1);

  if (preview || isSung) {
    return (
      <span
        style={{
          display: 'inline-block',
          marginRight: '0.28em',
          marginBottom: '0.08em',
          color: '#ffffff',
        }}
      >
        {word.text}
      </span>
    );
  }

  if (!isActive) {
    return (
      <span
        style={{
          display: 'inline-block',
          marginRight: '0.28em',
          marginBottom: '0.08em',
          color: 'rgba(255,255,255,0.40)',
        }}
      >
        {word.text}
      </span>
    );
  }

  if (wordSweep === 'smooth') {
    const pct = Math.round(progress * 100);
    return (
      <span
        style={{
          display: 'inline-block',
          marginRight: '0.28em',
          marginBottom: '0.08em',
          backgroundImage: `linear-gradient(90deg, ${accentColor} 0% ${pct}%, rgba(255,255,255,0.46) ${pct}% 100%)`,
          WebkitBackgroundClip: 'text',
          WebkitTextFillColor: 'transparent',
          filter: `drop-shadow(0 0 16px ${accentColor}66)`,
          scale: '1.055',
        }}
      >
        {word.text}
      </span>
    );
  }

  return (
    <span
      style={{
        display: 'inline-block',
        marginRight: '0.28em',
        marginBottom: '0.08em',
        color: accentColor,
        textShadow: `0 0 ${16 + progress * 18}px ${accentColor}aa`,
        scale: '1.055',
      }}
    >
      {word.text}
    </span>
  );
};

export const KaraokeStage = ({
  manifest,
  props,
}: {
  manifest: KaraokeManifest;
  props: KaraokeProps;
}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames, width, height} = useVideoConfig();
  const isVertical = height > width;
  const songTime = clamp(props.trimStartSec + (frame / fps) * props.speed, 0, manifest.duration);
  const progress = clamp(frame / Math.max(1, durationInFrames - 1), 0, 1);

  const lang = resolveUiLanguage(props.uiLanguage, manifest.language);
  const copy = getUiCopy(lang);
  const accent = props.accentColor;
  const secondary = props.secondaryColor;
  const bg = props.backgroundColor;

  const firstLine = manifest.lyrics[0];
  const lastLine = manifest.lyrics[manifest.lyrics.length - 1];
  const activeIndex = manifest.lyrics.findIndex(
    (line) => songTime >= line.start && songTime <= line.end,
  );
  const upcomingIndex = manifest.lyrics.findIndex((line) => songTime < line.start);
  const isReady = Boolean(firstLine && songTime < firstLine.start);
  const isFinished = Boolean(lastLine && songTime > lastLine.end + 0.55);

  const displayIndex =
    activeIndex >= 0
      ? activeIndex
      : upcomingIndex >= 0
        ? upcomingIndex
        : Math.max(0, manifest.lyrics.length - 1);
  const currentLine: LyricLine | undefined = manifest.lyrics[displayIndex];
  const nextLine: LyricLine | undefined = manifest.lyrics[displayIndex + 1];

  const isPreview = activeIndex === -1 && upcomingIndex !== -1;
  const secondsUntilLine = currentLine ? Math.max(0, currentLine.start - songTime) : 0;
  const isGoldCue = !isReady && !isPreview;
  const cueLabel = isReady
    ? copy.firstLine
    : isPreview
      ? copy.upNext
      : displayIndex === manifest.lyrics.length - 1
        ? copy.lastLine
        : copy.now;
  const cueDetail = isPreview
    ? copy.startsIn(Math.max(1, Math.ceil(secondsUntilLine)))
    : copy.lineOf(displayIndex + 1, manifest.lyrics.length);

  const lineProgress =
    currentLine && !isPreview
      ? clamp((songTime - currentLine.start) / Math.max(0.02, currentLine.end - currentLine.start), 0, 1)
      : 0;

  const sidePad = isVertical ? 56 : 72;
  const headerTop = isVertical ? 116 : 44;
  const bottomBarOffset = isVertical ? 164 : 48;
  const headerTitle =
    props.showArtist && manifest.artist ? `${manifest.title} — ${manifest.artist}` : manifest.title;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bg,
        color: '#ffffff',
        fontFamily:
          'Avenir Next, Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif',
        overflow: 'hidden',
        WebkitFontSmoothing: 'antialiased',
      }}
    >
      <Interactive.Div
        name="Background Glow"
        style={{
          position: 'absolute',
          inset: 0,
          background: `radial-gradient(circle at 50% 44%, ${secondary}18, transparent 36%), radial-gradient(circle at 50% 90%, ${accent}14, transparent 38%), linear-gradient(180deg, #0b1020 0%, ${bg} 62%, #04050a 100%)`,
        }}
      />

      <Interactive.Div
        name="Header"
        style={{
          position: 'absolute',
          top: headerTop,
          left: sidePad,
          right: sidePad,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 28,
          fontSize: isVertical ? 26 : 28,
          fontWeight: 750,
          color: 'rgba(255,255,255,0.78)',
        }}
      >
        <div
          style={{
            minWidth: 0,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
        >
          {headerTitle}
        </div>
        <div style={{flexShrink: 0, fontVariantNumeric: 'tabular-nums', color: 'rgba(255,255,255,0.9)'}}>
          {formatClock(songTime)} <span style={{color: 'rgba(255,255,255,0.38)'}}>/</span>{' '}
          {formatClock(manifest.duration)}
        </div>
      </Interactive.Div>

      {isFinished ? (
        <Interactive.Div
          name="End Screen"
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: `${headerTop + 80}px ${sidePad}px ${bottomBarOffset + 60}px`,
            textAlign: 'center',
          }}
        >
          <div
            style={{
              color: accent,
              fontSize: isVertical ? 116 : 146,
              lineHeight: 0.95,
              fontWeight: 950,
              letterSpacing: 6,
              textTransform: 'uppercase',
              textShadow: `0 0 48px ${accent}38`,
            }}
          >
            {copy.end}
          </div>
          <div
            style={{
              marginTop: 28,
              color: 'rgba(255,255,255,0.78)',
              fontSize: isVertical ? 40 : 48,
              lineHeight: 1.2,
              fontWeight: 700,
              textWrap: 'balance',
            }}
          >
            {headerTitle}
          </div>
        </Interactive.Div>
      ) : currentLine ? (
        <Interactive.Div
          name="Stage Lyrics"
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: isVertical
              ? `${headerTop + 90}px 52px ${bottomBarOffset + 90}px`
              : '128px 96px 148px',
          }}
        >
          <div style={{width: '100%', maxWidth: isVertical ? 976 : 1640}}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 16,
                marginBottom: isVertical ? 28 : 24,
                fontSize: isVertical ? 24 : 26,
                lineHeight: 1,
                fontWeight: 900,
                letterSpacing: 3.2,
                textTransform: 'uppercase',
              }}
            >
              <span
                style={{
                  padding: '11px 20px 12px',
                  borderRadius: 999,
                  color: bg,
                  background: isGoldCue ? accent : secondary,
                }}
              >
                {cueLabel}
              </span>
              <span style={{color: 'rgba(255,255,255,0.68)', fontVariantNumeric: 'tabular-nums'}}>
                {cueDetail}
              </span>
            </div>

            <div
              style={{
                position: 'relative',
                width: '100%',
                minHeight: isVertical ? 360 : 320,
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                padding: isVertical ? '48px 42px 58px' : '46px 64px 56px',
                borderRadius: 34,
                border: `2px solid ${isPreview ? `${secondary}48` : `${accent}56`}`,
                background: isPreview ? 'rgba(17,28,44,0.90)' : 'rgba(24,23,28,0.94)',
                boxShadow: isPreview
                  ? `0 26px 90px rgba(0,0,0,0.44), 0 0 54px ${secondary}14`
                  : `0 26px 90px rgba(0,0,0,0.50), 0 0 58px ${accent}18`,
                textAlign: 'center',
              }}
            >
              <div
                style={{
                  fontSize: fontSizeForLine(currentLine.text, isVertical),
                  lineHeight: 1.14,
                  fontWeight: 900,
                  letterSpacing: isVertical ? -1.4 : -2.0,
                  textWrap: 'balance',
                  overflowWrap: 'break-word',
                }}
              >
                {currentLine.words.map((word, idx) => (
                  <WordSpan
                    key={`${idx}-${word.start}-${word.text}`}
                    word={word}
                    songTime={songTime}
                    preview={isPreview}
                    wordSweep={props.wordSweep}
                    accentColor={accent}
                  />
                ))}
              </div>
              {!isPreview ? (
                <div
                  style={{
                    position: 'absolute',
                    left: isVertical ? 42 : 64,
                    right: isVertical ? 42 : 64,
                    bottom: 26,
                    height: 7,
                    borderRadius: 999,
                    overflow: 'hidden',
                    background: 'rgba(255,255,255,0.12)',
                  }}
                >
                  <div
                    style={{
                      width: `${lineProgress * 100}%`,
                      height: '100%',
                      borderRadius: 999,
                      background: accent,
                    }}
                  />
                </div>
              ) : null}
            </div>

            {!isReady && nextLine ? (
              <div
                style={{
                  width: '100%',
                  marginTop: isVertical ? 38 : 32,
                  padding: isVertical ? '0 24px' : '0 54px',
                  textAlign: 'center',
                }}
              >
                <div
                  style={{
                    marginBottom: 12,
                    color: secondary,
                    fontSize: isVertical ? 21 : 22,
                    lineHeight: 1,
                    fontWeight: 900,
                    letterSpacing: 3.8,
                    textTransform: 'uppercase',
                  }}
                >
                  {copy.next}
                </div>
                <div
                  style={{
                    color: 'rgba(255,255,255,0.74)',
                    fontSize: isVertical
                      ? nextLine.text.length > 52
                        ? 34
                        : 40
                      : nextLine.text.length > 70
                        ? 40
                        : 46,
                    lineHeight: 1.24,
                    fontWeight: 700,
                    letterSpacing: -0.6,
                    textWrap: 'balance',
                    overflowWrap: 'break-word',
                  }}
                >
                  {nextLine.text}
                </div>
              </div>
            ) : null}
          </div>
        </Interactive.Div>
      ) : null}

      <Interactive.Div
        name="Song Progress"
        style={{
          position: 'absolute',
          left: sidePad,
          right: sidePad,
          bottom: bottomBarOffset,
          height: 10,
          borderRadius: 999,
          overflow: 'hidden',
          background: 'rgba(255,255,255,0.12)',
        }}
      >
        <div
          style={{
            width: `${interpolate(progress, [0, 1], [0, 100])}%`,
            height: '100%',
            borderRadius: 999,
            background: accent,
            boxShadow: `0 0 24px ${accent}`,
          }}
        />
      </Interactive.Div>
    </AbsoluteFill>
  );
};
