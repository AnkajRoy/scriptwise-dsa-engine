import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { ComplexityConfig } from '../types';

export interface ComplexityRaceProps {
  config: ComplexityConfig;
  stepFrame: number;
  containerWidth?: number;
}

export function resolveComplexityHeading(stepTitle: string, _configTitle?: string): string {
  const title = (stepTitle || '').trim();
  const hasComparisonWording = /\bvs\b|complexity|o\s*\(/i.test(title);
  if (hasComparisonWording) {
    return title;
  }
  return 'Brute Force vs Optimal';
}

export function resolveBarOpsLabel(bar: {
  displayOps?: string;
  detail?: string;
  notation?: string;
  value?: string;
  operations?: number;
}): string {
  const explicit = (bar.displayOps ?? '').trim();
  if (explicit) return explicit;
  const detail = (bar.detail ?? '').trim();
  if (detail) return detail;
  if (typeof bar.operations === 'number' && Number.isFinite(bar.operations)) {
    return `${bar.operations.toLocaleString()} ops`;
  }
  const fallback = (bar.notation ?? bar.value ?? '').trim();
  return fallback || 'See code';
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
    config: { damping: 22, stiffness: 320 },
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
        transform: `translateY(${(1 - cardIn) * 14}px)`,
        opacity: 1,
        boxSizing: 'border-box',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 16,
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
              flexShrink: 0,
              whiteSpace: 'nowrap',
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
            marginBottom: 28,
          }}
        >
          {config.subtitle}
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 30 }}>
        {(config.bars ?? []).map((bar, idx) => {
          const raceProgress = spring({
            frame: Math.max(0, stepFrame - idx * 3),
            fps,
            config: {
              damping: 22,
              stiffness: 200,
              mass: 0.9,
            },
          });

          const rawRatio =
            bar.ratio ?? (typeof bar.pct === 'number' ? bar.pct / 100 : 0.15);
          const ratio = Number.isFinite(rawRatio)
            ? Math.max(0, Math.min(1, rawRatio))
            : 0.15;
          const color =
            bar.color ??
            (bar.tone === 'red'
              ? '#F87171'
              : bar.tone === 'yellow'
                ? '#FACC15'
                : '#34D399');
          const notation = (bar.notation ?? bar.value ?? '').trim();
          const badge = (bar.badge ?? (bar.tone === 'red' ? 'SLOW' : 'FAST')).trim();

          const isGreenOptimal =
            bar.tone === 'green' || color.toUpperCase() === '#34D399';
          const minWidthPct = isGreenOptimal ? 12 : 8;
          const targetPct = Math.max(minWidthPct, Math.min(100, ratio * 100));
          const widthPct = Math.max(
            minWidthPct,
            Math.min(100, targetPct * Math.max(0.35, raceProgress))
          );

          // Always render crisp, non-blank right-aligned ops label on BOTH bars
          const opsLabel = resolveBarOpsLabel(bar);

          return (
            <div key={`${bar.label}-${notation}-${idx}`} style={{ width: '100%' }}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 16,
                  marginBottom: 12,
                  flexWrap: 'wrap',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 12,
                    minWidth: 0,
                    flexShrink: 1,
                  }}
                >
                  <span
                    style={{
                      fontFamily: "'Inter', sans-serif",
                      fontSize: 26,
                      fontWeight: 800,
                      color: COLORS.text,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {bar.label}
                  </span>
                  {notation && (
                    <span
                      style={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: 20,
                        fontWeight: 700,
                        color,
                        padding: '4px 12px',
                        borderRadius: 10,
                        backgroundColor: `${color}20`,
                        border: `1.5px solid ${color}75`,
                        whiteSpace: 'nowrap',
                        flexShrink: 0,
                      }}
                    >
                      {notation}
                    </span>
                  )}
                </div>

                {/* Guaranteed high-contrast >=22px right-aligned displayOps label */}
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 24,
                    fontWeight: 700,
                    color,
                    backgroundColor: 'rgba(10, 15, 26, 0.85)',
                    border: `1.5px solid ${color}55`,
                    padding: '4px 14px',
                    borderRadius: 10,
                    whiteSpace: 'nowrap',
                    textAlign: 'right',
                    flexShrink: 0,
                  }}
                >
                  {opsLabel}
                </span>
              </div>

              <div
                style={{
                  width: '100%',
                  height: 46,
                  borderRadius: 14,
                  backgroundColor: '#0A0F1A',
                  border: `1.5px solid ${COLORS.border}`,
                  overflow: 'hidden',
                  position: 'relative',
                  boxSizing: 'border-box',
                }}
              >
                <div
                  style={{
                    width: `${widthPct}%`,
                    height: '100%',
                    borderRadius: 12,
                    background: `linear-gradient(90deg, ${color}CC, ${color})`,
                    boxShadow: `0 0 26px ${color}60`,
                  }}
                />
                {badge && (
                  <span
                    style={{
                      position: 'absolute',
                      right: 16,
                      top: '50%',
                      transform: 'translateY(-50%)',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 20,
                      fontWeight: 800,
                      letterSpacing: '0.06em',
                      color: widthPct > 78 ? '#0B0F1A' : color,
                      backgroundColor: widthPct > 78 ? 'transparent' : 'rgba(10, 15, 26, 0.72)',
                      padding: widthPct > 78 ? '0' : '2px 10px',
                      borderRadius: 8,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {badge}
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
