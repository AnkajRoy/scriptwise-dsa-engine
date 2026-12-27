import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { ComplexityConfig } from '../types';

export interface ComplexityRaceProps {
  config: ComplexityConfig;
  stepFrame: number;
  containerWidth?: number;
}

export const ComplexityRace: React.FC<ComplexityRaceProps> = ({
  config,
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
}) => {
  const { fps } = useVideoConfig();

  const cardIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 16, stiffness: 140 },
  });

  return (
    <div
      style={{
        width: containerWidth,
        padding: '34px 32px',
        borderRadius: 28,
        backgroundColor: COLORS.surface,
        border: `1.5px solid ${COLORS.borderStrong}`,
        boxShadow: '0 24px 60px rgba(0, 0, 0, 0.45)',
        transform: `translateY(${(1 - cardIn) * 24}px)`,
        opacity: Math.min(1, cardIn + 0.15),
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 8,
        }}
      >
        <span
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 32,
            fontWeight: 800,
            color: COLORS.text,
            letterSpacing: '-0.02em',
          }}
        >
          {config.title}
        </span>
        {config.nLabel && (
          <span
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.brandBlue,
              backgroundColor: 'rgba(56, 189, 248, 0.14)',
              border: '1.5px solid rgba(56, 189, 248, 0.45)',
              padding: '6px 14px',
              borderRadius: 999,
            }}
          >
            {config.nLabel}
          </span>
        )}
      </div>

      {config.subtitle && (
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 22,
            color: COLORS.textMuted,
            marginBottom: 30,
          }}
        >
          {config.subtitle}
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 28 }}>
        {config.bars.map((bar, idx) => {
          const raceProgress = spring({
            frame: Math.max(0, stepFrame - idx * 6),
            fps,
            config: {
              damping: 20,
              stiffness: 75,
              mass: 1.1,
            },
          });

          const widthPct = Math.max(4, Math.min(100, bar.ratio * 100 * raceProgress));
          const liveOps = Math.round(bar.operations * Math.min(1, raceProgress));

          return (
            <div key={`${bar.label}-${bar.notation}`}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'baseline',
                  justifyContent: 'space-between',
                  marginBottom: 12,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <span
                    style={{
                      fontFamily: "'Inter', sans-serif",
                      fontSize: 26,
                      fontWeight: 700,
                      color: COLORS.text,
                    }}
                  >
                    {bar.label}
                  </span>
                  <span
                    style={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 22,
                      fontWeight: 700,
                      color: bar.color,
                      padding: '4px 12px',
                      borderRadius: 10,
                      backgroundColor: `${bar.color}20`,
                      border: `1.5px solid ${bar.color}70`,
                    }}
                  >
                    {bar.notation}
                  </span>
                </div>
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 24,
                    fontWeight: 700,
                    color: bar.color,
                  }}
                >
                  {raceProgress >= 0.96
                    ? bar.displayOps
                    : `${liveOps.toLocaleString()} ops`}
                </span>
              </div>

              <div
                style={{
                  width: '100%',
                  height: 44,
                  borderRadius: 14,
                  backgroundColor: '#0A0F1A',
                  border: `1px solid ${COLORS.border}`,
                  overflow: 'hidden',
                  position: 'relative',
                }}
              >
                <div
                  style={{
                    width: `${widthPct}%`,
                    height: '100%',
                    borderRadius: 12,
                    background: `linear-gradient(90deg, ${bar.color}CC, ${bar.color})`,
                    boxShadow: `0 0 26px ${bar.color}60`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'flex-end',
                    paddingRight: 14,
                  }}
                />
                {bar.badge && raceProgress > 0.65 && (
                  <span
                    style={{
                      position: 'absolute',
                      right: 16,
                      top: '50%',
                      transform: 'translateY(-50%)',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 18,
                      fontWeight: 700,
                      color: bar.ratio > 0.55 ? '#0B0F1A' : bar.color,
                    }}
                  >
                    {bar.badge}
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
