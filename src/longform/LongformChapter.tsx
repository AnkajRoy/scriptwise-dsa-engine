import React, { useMemo } from 'react';
import {
  AbsoluteFill,
  Audio,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { loadFont as loadInter } from '@remotion/google-fonts/Inter';
import { loadFont as loadJetBrainsMono } from '@remotion/google-fonts/JetBrainsMono';
import { ArrayStrip, CodeSync, ComplexityRace } from '../components';
import { COLORS } from '../constants';
import { ChapterTitleCard } from './ChapterTitleCard';
import { BrandWatermark } from './BrandWatermark';
import { DpGrid } from './DpGrid';
import type { LongformChapterTimeline, LongformStep } from './types';

loadInter('normal', {
  weights: ['400', '500', '600', '700', '800'],
  subsets: ['latin'],
});

loadJetBrainsMono('normal', {
  weights: ['400', '500', '600', '700'],
  subsets: ['latin'],
});

export interface LongformChapterProps {
  timeline: LongformChapterTimeline;
}

const ACCENT_BY_TONE: Record<string, string> = {
  neutral: COLORS.brandBlue,
  blue: COLORS.brandBlue,
  yellow: COLORS.yellow,
  red: COLORS.red,
  green: COLORS.green,
};

function normalizeArrayTone(tone?: string): 'neutral' | 'yellow' | 'red' | 'green' {
  if (tone === 'yellow' || tone === 'red' || tone === 'green') return tone;
  return 'neutral';
}

function findActiveStep(steps: LongformStep[], frame: number): LongformStep {
  for (let i = 0; i < steps.length; i++) {
    const s = steps[i];
    if (frame >= s.startFrame && frame < s.endFrame) {
      return s;
    }
  }
  return steps[steps.length - 1];
}

export const LongformChapter: React.FC<LongformChapterProps> = ({ timeline }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const activeStep = useMemo(
    () => findActiveStep(timeline.steps, frame),
    [timeline.steps, frame]
  );
  const stepFrame = Math.max(0, frame - activeStep.startFrame);
  const chapterProgress = Math.min(1, frame / Math.max(1, durationInFrames - 1));

  const headerIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 16, stiffness: 160 },
  });

  const codeSpec = activeStep.code ?? timeline.chapter.code;
  const toneKey = activeStep.expressionTone ?? 'neutral';
  const captionAccent = ACCENT_BY_TONE[toneKey] ?? ACCENT_BY_TONE.neutral;

  const isTitleCard = activeStep.kind === 'title_card';
  const isOutro = activeStep.kind === 'outro';

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 18% 20%, rgba(56, 189, 248, 0.14), transparent 44%), radial-gradient(circle at 86% 78%, rgba(129, 140, 248, 0.16), transparent 46%), linear-gradient(135deg, ${COLORS.bg} 0%, ${COLORS.bgAlt} 100%)`,
        color: COLORS.text,
        fontFamily: "'Inter', sans-serif",
      }}
    >
      {/* Subtle architectural grid */}
      <AbsoluteFill
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148,163,184,0.045) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.045) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          pointerEvents: 'none',
        }}
      />

      {/* Audio synced strictly to chapter timeline */}
      {timeline.audio.voFile && (
        <Audio src={staticFile(timeline.audio.voFile)} volume={1} />
      )}
      {timeline.audio.sfxFile && (
        <Audio src={staticFile(timeline.audio.sfxFile)} volume={0.45} />
      )}

      {/* 16:9 Stage padding */}
      <div
        style={{
          width: 1920,
          height: 1080,
          padding: '20px 48px 28px',
          boxSizing: 'border-box',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          gap: 18,
        }}
      >
        {/* Top bar */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div
            style={{
              width: '100%',
              height: 5,
              borderRadius: 999,
              backgroundColor: 'rgba(148, 163, 184, 0.16)',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                width: `${chapterProgress * 100}%`,
                height: '100%',
                borderRadius: 999,
                background: 'linear-gradient(90deg, #38BDF8, #818CF8, #34D399)',
              }}
            />
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              paddingRight: 360,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 14, minWidth: 0 }}>
              <span
                style={{
                  padding: '6px 16px',
                  borderRadius: 999,
                  backgroundColor: 'rgba(56, 189, 248, 0.16)',
                  border: '1.5px solid rgba(56, 189, 248, 0.5)',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 18,
                  fontWeight: 700,
                  color: COLORS.brandBlue,
                  flexShrink: 0,
                }}
              >
                {timeline.chapter.label}
              </span>
              <span
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 22,
                  fontWeight: 700,
                  color: COLORS.text,
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {isTitleCard ? timeline.episode.title : activeStep.title}
              </span>
              {!isTitleCard && (
                <span
                  style={{
                    padding: '5px 12px',
                    borderRadius: 999,
                    backgroundColor: COLORS.surface,
                    border: `1px solid ${COLORS.border}`,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 15,
                    fontWeight: 600,
                    color: COLORS.textMuted,
                    textTransform: 'uppercase',
                    flexShrink: 0,
                  }}
                >
                  {activeStep.phaseLabel}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Full-screen Title Card */}
        {isTitleCard && (
          <ChapterTitleCard
            chapterLabel={timeline.chapter.label}
            title={activeStep.title || timeline.chapter.title}
            subtitle={activeStep.subtitle ?? timeline.chapter.subtitle}
            episodeTitle={timeline.episode.title}
            handle={timeline.episode.handle}
            series={timeline.episode.series}
            stepFrame={stepFrame}
          />
        )}

        {/* Full-screen Outro Card */}
        {isOutro && (
          <ChapterTitleCard
            chapterLabel="NEXT UP • SUBSCRIBE"
            title={activeStep.title || `${timeline.episode.handle} • ${timeline.episode.series}`}
            subtitle={
              activeStep.subtitle ??
              'Like, subscribe & check the description timestamps to revise any chapter.'
            }
            episodeTitle={timeline.episode.title}
            handle={timeline.episode.handle}
            series={timeline.episode.series}
            stepFrame={stepFrame}
          />
        )}

        {/* Split-screen 16:9 Stage: Code LEFT | Visuals RIGHT */}
        {!isTitleCard && !isOutro && (
          <div
            style={{
              flex: 1,
              display: 'flex',
              flexDirection: 'row',
              gap: 34,
              alignItems: 'center',
              minHeight: 0,
            }}
          >
            {/* LEFT COLUMN: CodeSync (auto-fits long lines without clipping) */}
            {(() => {
              const leftPaneWidth = 860;
              const maxLineLen = codeSpec.lines.reduce(
                (mx, ln) => Math.max(mx, ln.length),
                0
              );
              const neededCodeWidth = Math.max(leftPaneWidth, Math.ceil(maxLineLen * 15.6 + 120));
              const codeScale = Math.min(1, leftPaneWidth / neededCodeWidth);
              return (
                <div
                  style={{
                    width: leftPaneWidth,
                    flexShrink: 0,
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'center',
                    gap: 18,
                    transform: `translateY(${(1 - headerIn) * 12}px)`,
                    opacity: Math.min(1, headerIn + 0.25),
                  }}
                >
                  <div
                    style={{
                      width: leftPaneWidth,
                      overflow: 'visible',
                    }}
                  >
                    <div
                      style={{
                        width: neededCodeWidth,
                        transform: codeScale < 1 ? `scale(${codeScale})` : undefined,
                        transformOrigin: 'left center',
                      }}
                    >
                      <CodeSync
                        filename={codeSpec.filename}
                        lines={codeSpec.lines}
                        activeLines={activeStep.activeLines ?? []}
                        stepFrame={stepFrame}
                        containerWidth={neededCodeWidth}
                      />
                    </div>
                  </div>

              {activeStep.bullets && activeStep.bullets.length > 0 && (
                <div
                  style={{
                    padding: '18px 22px',
                    borderRadius: 20,
                    backgroundColor: COLORS.surface,
                    border: `1.5px solid ${COLORS.border}`,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                  }}
                >
                  {activeStep.bullets.map((b, idx) => (
                    <div
                      key={idx}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 12,
                        fontSize: 20,
                        fontWeight: 600,
                        color: COLORS.text,
                      }}
                    >
                      <span
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: '50%',
                          backgroundColor: idx === 0 ? COLORS.brandBlue : COLORS.green,
                          flexShrink: 0,
                        }}
                      />
                      <span>{b}</span>
                    </div>
                  ))}
                </div>
              )}
                </div>
              );
            })()}

            {/* RIGHT COLUMN: Visual Stage (1D array/dp[], 2D DpGrid, and/or ComplexityRace) */}
            <div
              style={{
                flex: 1,
                minWidth: 0,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 22,
              }}
            >
              {activeStep.complexity && (
                <ComplexityRace
                  config={activeStep.complexity}
                  stepFrame={stepFrame}
                  containerWidth={960}
                />
              )}

              {activeStep.array && activeStep.array.length > 0 && (
                <ArrayStrip
                  values={activeStep.array}
                  cellStates={activeStep.cellStates}
                  pointers={activeStep.pointers}
                  stepFrame={stepFrame}
                  containerWidth={940}
                  expressionBadge={
                    activeStep.dpGrid ? undefined : activeStep.expressionBadge
                  }
                  expressionTone={normalizeArrayTone(activeStep.expressionTone)}
                  title={activeStep.arrayTitle ?? 'ARRAY / DP[]'}
                />
              )}

              {activeStep.dpGrid && (
                <DpGrid
                  spec={activeStep.dpGrid}
                  stepFrame={stepFrame}
                  maxWidth={960}
                  maxHeight={activeStep.array?.length ? 480 : 680}
                />
              )}

              {!activeStep.complexity &&
                !activeStep.array?.length &&
                !activeStep.dpGrid &&
                activeStep.expressionBadge && (
                  <div
                    style={{
                      padding: '28px 40px',
                      borderRadius: 24,
                      backgroundColor: COLORS.surface,
                      border: `2px solid ${captionAccent}`,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 32,
                      fontWeight: 700,
                      color: COLORS.text,
                      textAlign: 'center',
                    }}
                  >
                    {activeStep.expressionBadge}
                  </div>
                )}
            </div>
          </div>
        )}

        {/* Bottom synced caption bar */}
        <div
          style={{
            width: '100%',
            padding: '16px 28px',
            borderRadius: 18,
            backgroundColor: 'rgba(13, 17, 23, 0.92)',
            border: `1.5px solid ${COLORS.borderStrong}`,
            borderLeft: `6px solid ${captionAccent}`,
            fontFamily: "'Inter', sans-serif",
            fontSize: 25,
            fontWeight: 700,
            color: COLORS.text,
            textAlign: 'center',
            lineHeight: 1.3,
          }}
        >
          {activeStep.caption}
        </div>
      </div>

      {/* Persistent anti-reupload watermark fixed across every scene */}
      <BrandWatermark
        series={timeline.episode.series}
        handle={timeline.episode.handle}
        opacity={0.72}
      />
    </AbsoluteFill>
  );
};
