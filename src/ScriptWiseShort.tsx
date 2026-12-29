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
import {
  ArrayStrip,
  CaptionBar,
  CodeSync,
  ComplexityRace,
  HeaderBar,
  SafeZoneFrame,
  ScriptWiseOutro,
} from './components';
import { COLORS, DEFAULT_DM_RECIPIENTS } from './constants';
import type { TimelineData, TimelineStep } from './types';

loadInter('normal', {
  weights: ['400', '500', '600', '700', '800'],
  subsets: ['latin'],
});

loadJetBrainsMono('normal', {
  weights: ['400', '500', '600', '700'],
  subsets: ['latin'],
});

export interface ScriptWiseShortProps {
  timeline: TimelineData;
  showSafeZones?: boolean;
}

function findActiveStep(steps: TimelineStep[], frame: number): TimelineStep {
  for (let i = 0; i < steps.length; i++) {
    const s = steps[i];
    if (frame >= s.startFrame && frame < s.endFrame) {
      return s;
    }
  }
  return steps[steps.length - 1];
}

export const ScriptWiseShort: React.FC<ScriptWiseShortProps> = ({
  timeline,
  showSafeZones = false,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const activeStep = useMemo(
    () => findActiveStep(timeline.steps, frame),
    [timeline.steps, frame]
  );

  const stepFrame = Math.max(0, frame - activeStep.startFrame);
  const progress = Math.min(1, frame / Math.max(1, durationInFrames - 1));
  const titleIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 16, stiffness: 160 },
  });

  const arrayValues =
    activeStep.array ?? activeStep.arrayValues ?? timeline.episode.array;
  const activeLines = activeStep.activeLines ?? [];

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 20% 15%, rgba(56, 189, 248, 0.16), transparent 42%), radial-gradient(circle at 82% 78%, rgba(129, 140, 248, 0.16), transparent 45%), linear-gradient(180deg, ${COLORS.bg} 0%, ${COLORS.bgAlt} 100%)`,
        color: COLORS.text,
        fontFamily: "'Inter', sans-serif",
      }}
    >
      {/* Subtle architectural grid backdrop */}
      <AbsoluteFill
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148,163,184,0.05) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.05) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          pointerEvents: 'none',
        }}
      />

      {/* Audio tracks locked strictly to timeline.json */}
      {timeline.audio.voFile && (
        <Audio src={staticFile(timeline.audio.voFile)} volume={1} />
      )}
      {timeline.audio.sfxFile && (
        <Audio src={staticFile(timeline.audio.sfxFile)} volume={0.55} />
      )}

      <SafeZoneFrame showGuides={showSafeZones}>
        {/* Top chrome */}
        <HeaderBar
          dayLabel={timeline.episode.dayLabel}
          handle={timeline.episode.handle}
          series={timeline.episode.series}
          phaseLabel={activeStep.phaseLabel}
          progress={progress}
        />

        {/* Center stage */}
        <div
          style={{
            flex: 1,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            alignItems: 'center',
            gap: 28,
            paddingBlock: 18,
          }}
        >
          {/* Step Headline */}
          {activeStep.scene !== 'outro' && (
            <div
              style={{
                width: '100%',
                textAlign: 'center',
                transform: `translateY(${(1 - titleIn) * 18}px)`,
                opacity: Math.min(1, titleIn + 0.2),
              }}
            >
              <div
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: activeStep.scene === 'hook' ? 54 : 44,
                  fontWeight: 800,
                  lineHeight: 1.12,
                  letterSpacing: '-0.03em',
                  color: COLORS.text,
                }}
              >
                {activeStep.title}
              </div>
              {activeStep.scene === 'hook' && (
                <div
                  style={{
                    marginTop: 14,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 26,
                    fontWeight: 600,
                    color: COLORS.brandBlue,
                  }}
                >
                  {timeline.episode.subtitle}
                </div>
              )}
            </div>
          )}

          {/* Scene: Complexity Race */}
          {activeStep.scene === 'complexity_race' && activeStep.complexity && (
            <>
              <ComplexityRace
                config={activeStep.complexity}
                stepFrame={stepFrame}
              />
              {activeStep.bullets && activeStep.bullets.length > 0 && (
                <BulletCard bullets={activeStep.bullets} />
              )}
            </>
          )}

          {/* Scene: Outro + DM Share Sheet */}
          {activeStep.scene === 'outro' && (
            <ScriptWiseOutro
              handle={timeline.episode.handle}
              series={timeline.episode.series}
              recipients={
                timeline.episode.outroRecipients?.length
                  ? timeline.episode.outroRecipients
                  : DEFAULT_DM_RECIPIENTS
              }
              stepFrame={stepFrame}
            />
          )}

          {/* Scene: Summary */}
          {activeStep.scene === 'summary' && (
            <>
              <ArrayStrip
                values={arrayValues}
                cellStates={activeStep.cellStates}
                pointers={activeStep.pointers}
                stepFrame={stepFrame}
                expressionBadge={activeStep.expressionBadge}
                expressionTone={activeStep.expressionTone}
                title={
                  timeline.episode.target !== undefined
                    ? `TARGET SUM = ${timeline.episode.target}`
                    : 'RESULT'
                }
              />
              {activeStep.bullets && activeStep.bullets.length > 0 && (
                <BulletCard bullets={activeStep.bullets} />
              )}
            </>
          )}

          {/* Scene: Hook / Brute Force / Optimal dry-run */}
          {(activeStep.scene === 'hook' ||
            activeStep.scene === 'brute_force' ||
            activeStep.scene === 'optimal') && (
            <>
              <ArrayStrip
                values={arrayValues}
                cellStates={activeStep.cellStates}
                pointers={activeStep.pointers}
                stepFrame={stepFrame}
                expressionBadge={activeStep.expressionBadge}
                expressionTone={activeStep.expressionTone}
                title={
                  timeline.episode.target !== undefined
                    ? `SORTED ARRAY • TARGET = ${timeline.episode.target}`
                    : arrayValues.some((v) => typeof v === 'string')
                      ? 'INPUT STRING'
                      : 'SORTED ARRAY'
                }
              />

              {timeline.episode.code.lines.length > 0 && (
                <CodeSync
                  filename={timeline.episode.code.filename}
                  lines={timeline.episode.code.lines}
                  activeLines={activeLines}
                  stepFrame={stepFrame}
                />
              )}
            </>
          )}
        </div>

        {/* Synced caption bar */}
        <CaptionBar
          text={activeStep.caption}
          stepFrame={stepFrame}
          tone={activeStep.expressionTone ?? 'neutral'}
        />
      </SafeZoneFrame>
    </AbsoluteFill>
  );
};

const BulletCard: React.FC<{ bullets: string[] }> = ({ bullets }) => (
  <div
    style={{
      width: '100%',
      padding: '24px 28px',
      borderRadius: 24,
      backgroundColor: COLORS.surface,
      border: `1.5px solid ${COLORS.border}`,
      display: 'flex',
      flexDirection: 'column',
      gap: 14,
    }}
  >
    {bullets.map((item, idx) => (
      <div
        key={idx}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          fontFamily: "'Inter', sans-serif",
          fontSize: 25,
          fontWeight: 600,
          color: COLORS.text,
        }}
      >
        <span
          style={{
            width: 12,
            height: 12,
            borderRadius: '50%',
            backgroundColor: idx === 0 ? COLORS.red : COLORS.green,
            flexShrink: 0,
          }}
        />
        <span>{item}</span>
      </div>
    ))}
  </div>
);
