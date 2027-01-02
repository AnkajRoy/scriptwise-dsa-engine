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
  CaptionBar,
  CodeSync,
  ComplexityRace,
  HeaderBar,
  SafeZoneFrame,
  ScriptWiseOutro,
  StackView,
  VisualStage,
  getDefaultVisualLabel,
  resolveComplexityHeading,
  resolveVisualType,
} from './components';
import { COLORS, DEFAULT_DM_RECIPIENTS, SAFE_ZONE } from './constants';
import type { TimelineData, TimelineStep, VisualType } from './types';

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

function buildArrayTitle(
  episode: TimelineData['episode'],
  arrayValues: (number | string)[],
  isSummary = false,
  visualType: VisualType = 'array'
): string {
  const baseLabel =
    episode.arrayLabel?.trim() ||
    getDefaultVisualLabel(visualType, arrayValues, isSummary);
  // Dedicated adaptive views already render a topic pill on the right of the header.
  if (
    visualType !== 'array' &&
    visualType !== 'stack' &&
    visualType !== 'linked_list'
  ) {
    return baseLabel;
  }
  const hasTarget =
    episode.target !== undefined &&
    episode.target !== null &&
    String(episode.target).trim() !== '';
  if (!hasTarget) {
    return baseLabel;
  }
  const targetLabel = episode.targetLabel?.trim() || 'TARGET';
  return isSummary
    ? `${targetLabel} = ${episode.target}`
    : `${baseLabel} • ${targetLabel} = ${episode.target}`;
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
  // Snappy 150-220ms slide with immediate full opacity (zero ghosting between scenes)
  const titleIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 22, stiffness: 320 },
  });

  const arrayValues =
    activeStep.array ?? activeStep.arrayValues ?? timeline.episode.array;
  const activeLines = activeStep.activeLines ?? [];

  const visualType = resolveVisualType(timeline.episode, activeStep);

  const stackItems = activeStep.stackItems ?? activeStep.stackValues;
  const showStack =
    Array.isArray(stackItems) ||
    Boolean(activeStep.stackAction && activeStep.stackAction !== 'idle');
  const resolvedStackItems = Array.isArray(stackItems) ? stackItems : [];

  const arrayTitle = buildArrayTitle(
    timeline.episode,
    arrayValues,
    activeStep.scene === 'summary',
    visualType
  );
  const hasSummaryBullets = Boolean(
    activeStep.bullets && activeStep.bullets.length > 0
  );

  const gridShiftX = (frame * 0.35) % 64;
  const gridShiftY = (frame * 0.2) % 64;
  // Subtle rhythmic 2.6s (78f) micro-motion keeps active steps lively without breaking VisualStage layouts
  const microPulse = 1 + 0.006 * Math.sin((frame / 78) * Math.PI * 2);

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 20% 15%, rgba(56, 189, 248, 0.16), transparent 42%), radial-gradient(circle at 82% 78%, rgba(129, 140, 248, 0.16), transparent 45%), linear-gradient(180deg, ${COLORS.bg} 0%, ${COLORS.bgAlt} 100%)`,
        color: COLORS.text,
        fontFamily: "'Inter', sans-serif",
      }}
    >
      {/* Subtle animated architectural grid backdrop */}
      <AbsoluteFill
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148,163,184,0.055) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.055) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          backgroundPosition: `${gridShiftX.toFixed(2)}px ${gridShiftY.toFixed(2)}px`,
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
        {/* Top chrome with fixed top-right brand watermark pill */}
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
            minHeight: 0,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            alignItems: 'center',
            gap: 24,
            paddingBlock: 14,
            overflow: 'hidden',
          }}
        >
          {/* Step Headline */}
          {activeStep.scene !== 'outro' && (
            <div
              style={{
                width: '100%',
                textAlign: 'center',
                transform: `translateY(${(1 - titleIn) * 10}px)`,
                opacity: 1,
                flexShrink: 0,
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
                {activeStep.scene === 'complexity_race'
                  ? resolveComplexityHeading(
                      activeStep.title,
                      activeStep.complexity?.title
                    )
                  : activeStep.title}
              </div>
              {activeStep.scene === 'hook' && timeline.episode.subtitle && (
                <div
                  style={{
                    marginTop: 12,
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

          {/* Scene: Optional Concept-Intro / Question Card */}
          {(activeStep.scene === 'concept' ||
            activeStep.scene === 'question') && (
            <ConceptCard
              text={activeStep.conceptText ?? activeStep.caption}
              subtitle={activeStep.conceptSubtitle ?? activeStep.expressionBadge}
              badgeLabel={
                activeStep.scene === 'question' ||
                activeStep.phaseLabel.trim().toUpperCase() === 'QUESTION'
                  ? 'QUESTION'
                  : 'KEY CONCEPT'
              }
              bullets={activeStep.bullets}
              stackItems={showStack ? resolvedStackItems : undefined}
              stackAction={activeStep.stackAction}
              stackActionItem={activeStep.stackActionItem}
              stackLabel={activeStep.stackLabel}
              stepFrame={stepFrame}
            />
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

          {/* Scene: Summary (clean non-overlapping layout: hide array row when bullets exist) */}
          {activeStep.scene === 'summary' && (
            <div
              style={{
                width: '100%',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 26,
                flexShrink: 0,
              }}
            >
              {!hasSummaryBullets && (
                <VisualStage
                  visualType={visualType}
                  episode={timeline.episode}
                  step={activeStep}
                  values={arrayValues}
                  stepFrame={stepFrame}
                  title={arrayTitle}
                />
              )}

              {hasSummaryBullets && activeStep.expressionBadge && (
                <div
                  style={{
                    padding: '16px 32px',
                    borderRadius: 18,
                    backgroundColor: COLORS.greenBg,
                    border: `2px solid ${COLORS.greenBorder}`,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 28,
                    fontWeight: 800,
                    color: '#A7F3D0',
                    textAlign: 'center',
                    boxShadow: '0 0 28px rgba(52, 211, 153, 0.25)',
                  }}
                >
                  {activeStep.expressionBadge}
                </div>
              )}

              {hasSummaryBullets && (
                <BulletCard
                  bullets={activeStep.bullets!}
                  headerLabel="SAVE FOR INTERVIEWS"
                />
              )}
            </div>
          )}

          {/* Scene: Hook / Brute Force / Optimal dry-run */}
          {(activeStep.scene === 'hook' ||
            activeStep.scene === 'brute_force' ||
            activeStep.scene === 'optimal') && (
            <>
              <div
                style={{
                  transform: `scale(${microPulse.toFixed(4)})`,
                  transformOrigin: 'center center',
                  display: 'flex',
                  justifyContent: 'center',
                }}
              >
                <VisualStage
                  visualType={visualType}
                  episode={timeline.episode}
                  step={activeStep}
                  values={arrayValues}
                  stepFrame={stepFrame}
                  title={arrayTitle}
                />
              </div>

              {showStack && timeline.episode.code.lines.length > 0 ? (
                <div
                  style={{
                    width: SAFE_ZONE.CONTENT_WIDTH,
                    display: 'flex',
                    flexDirection: 'row',
                    alignItems: 'flex-start',
                    justifyContent: 'space-between',
                    gap: 22,
                    flexShrink: 0,
                  }}
                >
                  <StackView
                    items={resolvedStackItems}
                    action={activeStep.stackAction}
                    actionItem={activeStep.stackActionItem}
                    label={activeStep.stackLabel ?? 'STACK'}
                    stepFrame={stepFrame}
                    width={252}
                  />
                  <ScaledCodePane
                    filename={timeline.episode.code.filename}
                    lines={timeline.episode.code.lines}
                    activeLines={activeLines}
                    stepFrame={stepFrame}
                    targetWidth={SAFE_ZONE.CONTENT_WIDTH - 252 - 22}
                  />
                </div>
              ) : showStack ? (
                <StackView
                  items={resolvedStackItems}
                  action={activeStep.stackAction}
                  actionItem={activeStep.stackActionItem}
                  label={activeStep.stackLabel ?? 'STACK'}
                  stepFrame={stepFrame}
                  width={360}
                />
              ) : (
                timeline.episode.code.lines.length > 0 && (
                  <CodeSync
                    filename={timeline.episode.code.filename}
                    lines={timeline.episode.code.lines}
                    activeLines={activeLines}
                    stepFrame={stepFrame}
                  />
                )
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

const ScaledCodePane: React.FC<{
  filename: string;
  lines: string[];
  activeLines: number[];
  stepFrame: number;
  targetWidth: number;
}> = ({ filename, lines, activeLines, stepFrame, targetWidth }) => {
  const maxLineLen = lines.reduce((mx, ln) => Math.max(mx, ln.length), 0);
  const naturalWidth = Math.max(targetWidth, Math.ceil(maxLineLen * 15.2 + 120));
  const scale = Math.min(1, targetWidth / naturalWidth);
  return (
    <div style={{ width: targetWidth, overflow: 'hidden', flexShrink: 0 }}>
      <div
        style={{
          width: naturalWidth,
          transform: scale < 1 ? `scale(${scale})` : undefined,
          transformOrigin: 'top left',
        }}
      >
        <CodeSync
          filename={filename}
          lines={lines}
          activeLines={activeLines}
          stepFrame={stepFrame}
          containerWidth={naturalWidth}
        />
      </div>
    </div>
  );
};

const ConceptCard: React.FC<{
  text: string;
  subtitle?: string;
  badgeLabel?: string;
  bullets?: string[];
  stackItems?: (number | string)[];
  stackAction?: string;
  stackActionItem?: number | string;
  stackLabel?: string;
  stepFrame: number;
}> = ({
  text,
  subtitle,
  badgeLabel = 'KEY CONCEPT',
  bullets,
  stackItems,
  stackAction,
  stackActionItem,
  stackLabel,
  stepFrame,
}) => {
  const { fps } = useVideoConfig();
  const isQuestion = badgeLabel.trim().toUpperCase() === 'QUESTION';
  const cardIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 22, stiffness: 320 },
  });

  return (
    <div
      style={{
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: 24,
        transform: `translateY(${(1 - cardIn) * 12}px)`,
        opacity: 1,
        flexShrink: 0,
      }}
    >
      <div
        style={{
          width: '100%',
          padding: '36px 34px',
          borderRadius: 28,
          background: isQuestion
            ? 'linear-gradient(145deg, rgba(251, 191, 36, 0.14), rgba(56, 189, 248, 0.10))'
            : 'linear-gradient(145deg, rgba(56, 189, 248, 0.14), rgba(129, 140, 248, 0.14))',
          border: isQuestion
            ? '2px solid rgba(251, 191, 36, 0.52)'
            : '2px solid rgba(56, 189, 248, 0.5)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.48)',
          display: 'flex',
          flexDirection: 'column',
          gap: 18,
          boxSizing: 'border-box',
        }}
      >
        <div
          style={{
            alignSelf: 'flex-start',
            padding: '7px 16px',
            borderRadius: 999,
            backgroundColor: isQuestion
              ? 'rgba(251, 191, 36, 0.18)'
              : 'rgba(56, 189, 248, 0.18)',
            border: isQuestion
              ? '1.5px solid rgba(251, 191, 36, 0.6)'
              : '1.5px solid rgba(56, 189, 248, 0.55)',
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 18,
            fontWeight: 800,
            color: isQuestion ? '#FCD34D' : COLORS.brandBlue,
            letterSpacing: '0.08em',
          }}
        >
          {badgeLabel}
        </div>

        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 34,
            fontWeight: 700,
            color: COLORS.text,
            lineHeight: 1.38,
          }}
        >
          {text}
        </div>

        {subtitle && (
          <div
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 22,
              fontWeight: 600,
              color: '#BAE6FD',
              padding: '10px 16px',
              borderRadius: 12,
              backgroundColor: 'rgba(13, 17, 23, 0.65)',
              border: `1px solid ${COLORS.borderStrong}`,
              alignSelf: 'flex-start',
            }}
          >
            {subtitle}
          </div>
        )}
      </div>

      {bullets && bullets.length > 0 && <BulletCard bullets={bullets} />}

      {stackItems !== undefined && (
        <StackView
          items={stackItems}
          action={stackAction}
          actionItem={stackActionItem}
          label={stackLabel ?? 'STACK'}
          stepFrame={stepFrame}
          width={340}
          maxVisible={4}
        />
      )}
    </div>
  );
};

const BulletCard: React.FC<{ bullets: string[]; headerLabel?: string }> = ({
  bullets,
  headerLabel,
}) => (
  <div
    style={{
      width: '100%',
      padding: '26px 28px',
      borderRadius: 24,
      backgroundColor: COLORS.surface,
      border: `1.5px solid ${headerLabel ? COLORS.greenBorder : COLORS.borderStrong}`,
      boxShadow: headerLabel ? '0 18px 44px rgba(0, 0, 0, 0.42)' : undefined,
      display: 'flex',
      flexDirection: 'column',
      gap: 18,
      boxSizing: 'border-box',
      flexShrink: 0,
    }}
  >
    {headerLabel && (
      <div
        style={{
          alignSelf: 'flex-start',
          padding: '6px 14px',
          borderRadius: 999,
          backgroundColor: 'rgba(52, 211, 153, 0.14)',
          border: `1.5px solid ${COLORS.green}`,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 15,
          fontWeight: 800,
          color: '#A7F3D0',
          letterSpacing: '0.08em',
        }}
      >
        {headerLabel}
      </div>
    )}
    {bullets.map((item, idx) => (
      <div
        key={idx}
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: 14,
          fontFamily: "'Inter', sans-serif",
          fontSize: 26,
          fontWeight: 600,
          lineHeight: 1.34,
          color: COLORS.text,
        }}
      >
        <span
          style={{
            width: 12,
            height: 12,
            marginTop: 11,
            borderRadius: '50%',
            backgroundColor: idx === 0 ? COLORS.brandBlue : COLORS.green,
            flexShrink: 0,
          }}
        />
        <span>{item}</span>
      </div>
    ))}
  </div>
);
