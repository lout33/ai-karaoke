import {AbsoluteFill, Interactive, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';
import {getUiCopy, resolveUiLanguage, type UiCopy} from './i18n';
import type {KaraokeProps} from './schema';
import type {KaraokeManifest, LyricLine} from './types';

type Paragraph = {
  startIndex: number;
  lines: LyricLine[];
};

const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max);

const formatClock = (seconds: number) => {
  const totalSeconds = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(totalSeconds / 60);
  const remainder = totalSeconds % 60;
  return `${minutes}:${String(remainder).padStart(2, '0')}`;
};

const buildAutomaticParagraphStarts = (lyrics: LyricLine[]) => {
  const starts = [0];
  let count = 0;
  for (let i = 0; i < lyrics.length; i += 1) {
    const prev = lyrics[i - 1];
    const line = lyrics[i];
    const longPause = Boolean(prev && line.start - prev.end >= 4.0);
    if (i > 0 && (count >= 4 || longPause)) {
      starts.push(i);
      count = 0;
    }
    count += 1;
  }
  return starts;
};

const buildParagraphs = (lyrics: LyricLine[], requestedStarts: number[] = []): Paragraph[] => {
  if (lyrics.length === 0) return [];
  const base = requestedStarts.length > 0 ? [0, ...requestedStarts] : buildAutomaticParagraphStarts(lyrics);
  const starts = Array.from(
    new Set(base.filter((i) => Number.isInteger(i) && i >= 0 && i < lyrics.length)),
  ).sort((a, b) => a - b);

  return starts.map((startIndex, idx) => {
    const endIndex = starts[idx + 1] ?? lyrics.length;
    return {startIndex, lines: lyrics.slice(startIndex, endIndex)};
  });
};

const fontSizeForParagraph = (paragraph: Paragraph, isVertical: boolean) => {
  const longest = Math.max(0, ...paragraph.lines.map((l) => l.text.length));
  const lineCount = paragraph.lines.length;
  let size = 56;
  if (lineCount >= 7) size = 36;
  else if (lineCount >= 5 || longest > 60) size = 44;
  else if (longest > 44) size = 50;
  return isVertical ? Math.round(size * 0.78) : size;
};

const ParagraphCard = ({
  paragraph,
  paragraphIndex,
  paragraphCount,
  displayIndex,
  songTime,
  preview,
  copy,
  accentColor,
  secondaryColor,
  wordSweep,
  isVertical,
}: {
  paragraph: Paragraph;
  paragraphIndex: number;
  paragraphCount: number;
  displayIndex: number;
  songTime: number;
  preview: boolean;
  copy: UiCopy;
  accentColor: string;
  secondaryColor: string;
  wordSweep: 'smooth' | 'snap';
  isVertical: boolean;
}) => {
  const activeColor = preview ? secondaryColor : accentColor;
  const rowBg = preview ? `${secondaryColor}1e` : `${accentColor}1e`;
  const fontSize = fontSizeForParagraph(paragraph, isVertical);
  const dense = paragraph.lines.length >= 7;
  const medium = paragraph.lines.length >= 5;
  const rowGap = isVertical ? (dense ? 8 : 12) : dense ? 8 : medium ? 12 : 16;
  const rowPad = isVertical ? (dense ? '8px 14px' : '10px 16px') : dense ? '8px 18px' : medium ? '10px 20px' : '14px 22px';

  return (
    <div
      style={{
        boxSizing: 'border-box',
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        padding: isVertical ? '32px 32px 28px' : dense ? '32px 48px 28px' : '40px 54px 34px',
        borderRadius: 30,
        border: '1px solid rgba(255,255,255,0.16)',
        backgroundColor: 'rgba(11,16,27,0.90)',
        boxShadow: '0 24px 80px rgba(0,0,0,0.36)',
        overflow: 'hidden',
      }}
    >
      <div style={{display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 20}}>
        <div>
          <div
            style={{
              color: 'rgba(255,255,255,0.58)',
              fontSize: 17,
              fontWeight: 900,
              letterSpacing: 1.6,
              textTransform: 'uppercase',
            }}
          >
            {copy.singAlong}
          </div>
          <div style={{marginTop: 8, color: '#ffffff', fontSize: isVertical ? 28 : 34, lineHeight: 1, fontWeight: 900}}>
            {copy.stanza(paragraphIndex + 1)}
          </div>
        </div>
        <div
          style={{
            color: 'rgba(255,255,255,0.62)',
            fontSize: 21,
            fontWeight: 760,
            fontVariantNumeric: 'tabular-nums',
          }}
        >
          {paragraphIndex + 1} / {paragraphCount}
        </div>
      </div>

      <div
        style={{
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: rowGap,
          marginTop: dense ? 14 : 20,
          marginBottom: dense ? 10 : 14,
        }}
      >
        {paragraph.lines.map((line, localIdx) => {
          const globalIdx = paragraph.startIndex + localIdx;
          const isCurrent = globalIdx === displayIndex;
          const isComplete = globalIdx < displayIndex;

          return (
            <div
              key={`${globalIdx}-${line.start}-${line.text}`}
              style={{
                padding: rowPad,
                borderLeft: `7px solid ${isCurrent ? activeColor : 'transparent'}`,
                borderRadius: 14,
                backgroundColor: isCurrent ? rowBg : 'transparent',
                fontSize,
                lineHeight: 1.24,
                fontWeight: isCurrent ? 880 : 620,
                textWrap: 'balance',
                overflowWrap: 'break-word',
                color: isComplete ? 'rgba(255,255,255,0.34)' : 'rgba(255,255,255,0.58)',
              }}
            >
              {!isCurrent ? (
                line.text
              ) : (
                line.words.map((word, wIdx) => {
                  const isPastWord = !preview && songTime > word.end;
                  const isActiveWord = !preview && songTime >= word.start && songTime <= word.end;
                  const wordProgress = clamp(
                    (songTime - word.start) / Math.max(0.02, word.end - word.start),
                    0,
                    1,
                  );

                  let color: string = preview ? '#ffffff' : isPastWord ? '#ffffff' : 'rgba(255,255,255,0.46)';
                  let extraStyle: Record<string, string | number> = {};
                  if (isActiveWord) {
                    if (wordSweep === 'smooth') {
                      const pct = Math.round(wordProgress * 100);
                      extraStyle = {
                        backgroundImage: `linear-gradient(90deg, ${activeColor} 0% ${pct}%, rgba(255,255,255,0.50) ${pct}% 100%)`,
                        WebkitBackgroundClip: 'text',
                        WebkitTextFillColor: 'transparent',
                        filter: `drop-shadow(0 0 12px ${activeColor}66)`,
                        scale: '1.045',
                      };
                    } else {
                      color = activeColor;
                      extraStyle = {
                        textShadow: `0 0 22px ${activeColor}88`,
                        scale: '1.045',
                      };
                    }
                  }

                  return (
                    <span key={`${globalIdx}-${wIdx}-${word.start}`}>
                      <span
                        style={{
                          display: 'inline-block',
                          color,
                          fontWeight: isActiveWord ? 950 : isPastWord ? 820 : undefined,
                          ...extraStyle,
                        }}
                      >
                        {word.text}
                      </span>
                      {wIdx < line.words.length - 1 ? ' ' : ''}
                    </span>
                  );
                })
              )}
            </div>
          );
        })}
      </div>

      <div style={{color: 'rgba(255,255,255,0.62)', fontSize: 19, lineHeight: 1.35}}>
        {copy.practiceHint}
      </div>
    </div>
  );
};

export const KaraokePractice = ({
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

  const paragraphs = buildParagraphs(manifest.lyrics, manifest.paragraphStarts);
  const lastLine = manifest.lyrics[manifest.lyrics.length - 1];
  const activeIndex = manifest.lyrics.findIndex(
    (line) => songTime >= line.start && songTime <= line.end,
  );
  const upcomingIndex = manifest.lyrics.findIndex((line) => songTime < line.start);
  const displayIndex =
    activeIndex >= 0
      ? activeIndex
      : upcomingIndex >= 0
        ? upcomingIndex
        : Math.max(0, manifest.lyrics.length - 1);
  const preview = activeIndex === -1 && upcomingIndex !== -1;
  const finished = Boolean(lastLine && songTime > lastLine.end + 0.55);

  const paragraphIndex = Math.max(
    0,
    paragraphs.findIndex(
      (p) => displayIndex >= p.startIndex && displayIndex < p.startIndex + p.lines.length,
    ),
  );
  const paragraph = paragraphs[paragraphIndex];

  const sidePad = isVertical ? 44 : 64;
  const headerTop = isVertical ? 116 : 38;
  const bottomBarOffset = isVertical ? 164 : 42;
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
          background: `radial-gradient(circle at 24% 44%, ${accent}14, transparent 34%), radial-gradient(circle at 82% 44%, ${secondary}12, transparent 32%), linear-gradient(180deg, #0b1020 0%, ${bg} 62%, #04050a 100%)`,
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
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 24,
          fontSize: isVertical ? 24 : 27,
          fontWeight: 760,
          color: 'rgba(255,255,255,0.78)',
        }}
      >
        <div style={{display: 'flex', alignItems: 'center', gap: 16, minWidth: 0}}>
          <div style={{minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}>
            {headerTitle}
          </div>
          <div
            style={{
              flexShrink: 0,
              padding: '8px 14px 9px',
              borderRadius: 999,
              border: `1px solid ${secondary}55`,
              color: secondary,
              fontSize: 16,
              fontWeight: 900,
              textTransform: 'uppercase',
            }}
          >
            {copy.practiceMode}
          </div>
        </div>
        <div style={{flexShrink: 0, fontVariantNumeric: 'tabular-nums', color: 'rgba(255,255,255,0.9)'}}>
          {formatClock(songTime)} <span style={{color: 'rgba(255,255,255,0.35)'}}>/</span>{' '}
          {formatClock(manifest.duration)}
        </div>
      </Interactive.Div>

      {finished ? (
        <Interactive.Div
          name="Practice Complete"
          style={{
            position: 'absolute',
            inset: 0,
            padding: `${headerTop + 86}px ${sidePad}px ${bottomBarOffset + 54}px`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <div
            style={{
              width: '100%',
              padding: isVertical ? 44 : 60,
              borderRadius: 30,
              border: `2px solid ${accent}4d`,
              backgroundColor: 'rgba(23,22,28,0.95)',
            }}
          >
            <div style={{color: accent, fontSize: 22, fontWeight: 950, textTransform: 'uppercase'}}>
              {copy.practiceComplete}
            </div>
            <div
              style={{
                marginTop: 22,
                fontSize: isVertical ? 68 : 96,
                lineHeight: 1.02,
                fontWeight: 950,
                letterSpacing: -2,
              }}
            >
              {copy.practiceEndTitle}
            </div>
            <div style={{marginTop: 26, color: 'rgba(255,255,255,0.70)', fontSize: isVertical ? 28 : 32, lineHeight: 1.35}}>
              {copy.practiceEndHint}
            </div>
          </div>
        </Interactive.Div>
      ) : paragraph ? (
        <Interactive.Div
          name="Stanza Card"
          style={{
            position: 'absolute',
            inset: 0,
            padding: `${headerTop + 84}px ${sidePad}px ${bottomBarOffset + 46}px`,
          }}
        >
          <ParagraphCard
            paragraph={paragraph}
            paragraphIndex={paragraphIndex}
            paragraphCount={paragraphs.length}
            displayIndex={displayIndex}
            songTime={songTime}
            preview={preview}
            copy={copy}
            accentColor={accent}
            secondaryColor={secondary}
            wordSweep={props.wordSweep}
            isVertical={isVertical}
          />
        </Interactive.Div>
      ) : null}

      <Interactive.Div
        name="Song Progress"
        style={{
          position: 'absolute',
          left: sidePad,
          right: sidePad,
          bottom: bottomBarOffset,
          height: 8,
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
          }}
        />
      </Interactive.Div>
    </AbsoluteFill>
  );
};
