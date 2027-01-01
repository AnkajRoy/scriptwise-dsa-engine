import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { CellState, PointerSpec } from '../types';

export interface BarChartViewProps {
  values: (number | string)[];
  waterLevels?: number[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  sceneKind?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

function computeTrappedWater(heights: number[]): number[] {
  const n = heights.length;
  if (n === 0) return [];
  const leftMax = new Array<number>(n).fill(0);
  const rightMax = new Array<number>(n).fill(0);
  leftMax[0] = heights[0];
  for (let i = 1; i < n; i++) leftMax[i] = Math.max(leftMax[i - 1], heights[i]);
  rightMax[n - 1] = heights[n - 1];
  for (let i = n - 2; i >= 0; i--) rightMax[i] = Math.max(rightMax[i + 1], heights[i]);
  return heights.map((h, i) => Math.max(0, Math.min(leftMax[i], rightMax[i]) - h));
}

export const BarChartView: React.FC<BarChartViewProps> = ({
  values,
  waterLevels,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'ELEVATION BARS',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();
  const heights = values.map((v) => {
    const num = Number(v);
    return Number.isFinite(num) && num >= 0 ? num : 0;
  });
  const n = Math.max(1, heights.length);
  const maxH = Math.max(1, ...heights);
  const computedWater =
    waterLevels && waterLevels.length === n ? waterLevels : computeTrappedWater(heights);

  // Fill water strictly in active/green columns on optimal steps, or all columns on summary
  const activeWater = computedWater.map((w, i) => {
    if (sceneKind === 'summary') return w;
    if (sceneKind === 'brute_force') return 0;
    if (sceneKind === 'hook') return w; // Preview silhouette on hook
    return cellStates[String(i)] === 'green' ? w : 0;
  });

  const shownTotal = activeWater.reduce((acc, w) => acc + w, 0);
  const waterRise = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 260 },
  });

  const maxBarPx = 228;
  const barW = Math.min(116, Math.floor((containerWidth - 130 - (n - 1) * 18) / n));
  const gap = 18;
  const badgeStyle = TONE_COLORS[expressionTone] ?? TONE_COLORS.neutral;

  return (
    <div
      style={{
        width: containerWidth,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      {/* Header row with running water counter */}
      <div
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 12,
          paddingInline: 6,
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 20,
            fontWeight: 600,
            color: COLORS.textMuted,
            letterSpacing: '0.1em',
          }}
        >
          {title}
        </span>

        <span
          style={{
            padding: '6px 16px',
            borderRadius: 999,
            backgroundColor: 'rgba(56, 189, 248, 0.18)',
            border: `2px solid ${COLORS.brandBlue}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 18,
            fontWeight: 800,
            color: '#BAE6FD',
          }}
        >
          water = {shownTotal}
        </span>
      </div>

      {/* Bar chart stage */}
      <div
        style={{
          width: containerWidth,
          padding: '26px 24px 20px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          boxSizing: 'border-box',
        }}
      >
        <div
          style={{
            display: 'flex',
            flexDirection: 'row',
            alignItems: 'flex-end',
            justifyContent: 'center',
            gap,
            height: maxBarPx + 34,
            borderBottom: `2.5px solid rgba(148, 163, 184, 0.45)`,
            paddingInline: 18,
            boxSizing: 'border-box',
          }}
        >
          {heights.map((h, idx) => {
            const st = cellStates[String(idx)] ?? 'default';
            const wallPx = Math.round((h / maxH) * maxBarPx);
            const rawWater = activeWater[idx];
            const isHookPreview = sceneKind === 'hook' && rawWater > 0;
            const waterPx = Math.round(
              (rawWater / maxH) * maxBarPx * (isHookPreview ? 1 : 0.4 + 0.6 * Math.min(1, waterRise))
            );
            const isWallHot = st === 'yellow' || st === 'red';
            const wallBg =
              st === 'red'
                ? 'linear-gradient(180deg, #F87171, #991B1B)'
                : isWallHot
                  ? 'linear-gradient(180deg, #FACC15, #B45309)'
                  : 'linear-gradient(180deg, #64748B, #334155)';
            const wallBorder =
              st === 'red' ? COLORS.red : isWallHot ? COLORS.yellow : '#94A3B8';

            return (
              <div
                key={`bc-${idx}`}
                style={{
                  width: barW,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'flex-end',
                  position: 'relative',
                }}
              >
                {/* Trapped water label above column */}
                {rawWater > 0 && (
                  <span
                    style={{
                      marginBottom: 4,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 15,
                      fontWeight: 800,
                      color: isHookPreview ? '#7DD3FC' : '#38BDF8',
                    }}
                  >
                    +{rawWater}
                  </span>
                )}

                {/* Water column stacked directly on top of elevation bar */}
                {waterPx > 0 && (
                  <div
                    style={{
                      width: barW,
                      height: waterPx,
                      borderTopLeftRadius: 8,
                      borderTopRightRadius: 8,
                      borderBottomLeftRadius: wallPx === 0 ? 4 : 0,
                      borderBottomRightRadius: wallPx === 0 ? 4 : 0,
                      background: isHookPreview
                        ? 'rgba(56, 189, 248, 0.22)'
                        : 'linear-gradient(180deg, rgba(56, 189, 248, 0.85), rgba(14, 165, 233, 0.65))',
                      border: isHookPreview
                        ? '2px dashed rgba(56, 189, 248, 0.65)'
                        : '2px solid #38BDF8',
                      boxShadow: isHookPreview
                        ? 'none'
                        : '0 0 22px rgba(56, 189, 248, 0.35)',
                      boxSizing: 'border-box',
                    }}
                  />
                )}

                {/* Elevation wall bar */}
                {wallPx > 0 && (
                  <div
                    style={{
                      width: barW,
                      height: wallPx,
                      borderTopLeftRadius: waterPx > 0 ? 0 : 10,
                      borderTopRightRadius: waterPx > 0 ? 0 : 10,
                      background: wallBg,
                      border: `2.5px solid ${wallBorder}`,
                      borderBottom: 'none',
                      display: 'flex',
                      alignItems: 'flex-start',
                      justifyContent: 'center',
                      paddingTop: 8,
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 22,
                      fontWeight: 800,
                      color: '#F8FAFC',
                      boxSizing: 'border-box',
                    }}
                  >
                    {h}
                  </div>
                )}

                {/* Zero-height floor marker */}
                {wallPx === 0 && (
                  <div
                    style={{
                      width: barW,
                      height: 6,
                      backgroundColor: '#475569',
                      borderRadius: 3,
                    }}
                  />
                )}
              </div>
            );
          })}
        </div>

        {/* Bottom height + pointer tags */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'row',
            justifyContent: 'center',
            gap,
            marginTop: 10,
            paddingInline: 18,
          }}
        >
          {heights.map((h, idx) => {
            const ptrHere = pointers.filter((p) => p.index === idx);
            return (
              <div
                key={`bcl-${idx}`}
                style={{
                  width: barW,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 4,
                }}
              >
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 14,
                    fontWeight: 700,
                    color: '#94A3B8',
                  }}
                >
                  h[{idx}]={h}
                </span>
                <div style={{ display: 'flex', gap: 4, minHeight: 22 }}>
                  {ptrHere.map((p) => (
                    <span
                      key={p.id}
                      style={{
                        padding: '1px 9px',
                        borderRadius: 999,
                        backgroundColor: `${p.color ?? COLORS.yellow}26`,
                        border: `1.5px solid ${p.color ?? COLORS.yellow}`,
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: 12,
                        fontWeight: 800,
                        color: p.color ?? COLORS.yellow,
                      }}
                    >
                      {p.label}
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Expression badge */}
      {expressionBadge && (
        <div
          style={{
            marginTop: 18,
            padding: '12px 26px',
            borderRadius: 16,
            backgroundColor: badgeStyle.bg,
            border: `2px solid ${badgeStyle.border}`,
            color: badgeStyle.text,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 26,
            fontWeight: 700,
            opacity: 1,
            textAlign: 'center',
            boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};
