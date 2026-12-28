import React from 'react';
import { spring, useCurrentFrame, useVideoConfig } from 'remotion';
import {
  CELL_STYLE_MAP,
  COLORS,
  SAFE_ZONE,
  computeArrayLayout,
} from '../constants';
import type { CellState, PointerSpec } from '../types';
import { Pointer } from './Pointer';

export interface ArrayStripProps {
  values: (number | string)[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

export const ArrayStrip: React.FC<ArrayStripProps> = ({
  values,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'SORTED ARRAY',
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const layout = computeArrayLayout(values.length, containerWidth);
  const topPointers = pointers.filter((p) => (p.position ?? 'top') === 'top');
  const bottomPointers = pointers.filter((p) => p.position === 'bottom');

  const getStackOffset = (list: PointerSpec[], idx: number) => {
    const target = list[idx].index;
    let count = 0;
    for (let i = 0; i < idx; i++) {
      if (list[i].index === target) count += 1;
    }
    return count;
  };

  const badgeStyle = TONE_COLORS[expressionTone] ?? TONE_COLORS.neutral;
  const badgePop = spring({
    frame: stepFrame,
    fps,
    config: { damping: 14, stiffness: 170 },
  });

  return (
    <div
      style={{
        width: containerWidth,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      <div
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 18,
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
        <div
          style={{
            display: 'flex',
            gap: 16,
            fontFamily: "'Inter', sans-serif",
            fontSize: 18,
            color: COLORS.textMuted,
          }}
        >
          <LegendDot color={COLORS.yellow} label="Check" />
          <LegendDot color={COLORS.red} label="Discard" />
          <LegendDot color={COLORS.green} label="Match" />
        </div>
      </div>

      {/* Top pointer lane */}
      <div
        style={{
          position: 'relative',
          width: containerWidth,
          height: topPointers.length > 0 ? 74 : 18,
        }}
      >
        {topPointers.map((ptr, i) => (
          <Pointer
            key={ptr.id}
            pointer={ptr}
            arrayLength={values.length}
            containerWidth={containerWidth}
            stepFrame={stepFrame}
            stackOffset={getStackOffset(topPointers, i)}
          />
        ))}
      </div>

      {/* Array cells */}
      <div
        style={{
          width: layout.totalWidth,
          display: 'flex',
          flexDirection: 'row',
          gap: layout.gap,
          justifyContent: 'center',
        }}
      >
        {values.map((val, idx) => {
          const state: CellState = cellStates[String(idx)] ?? 'default';
          const palette = CELL_STYLE_MAP[state] ?? CELL_STYLE_MAP.default;
          const mountScale = spring({
            frame: Math.max(0, frame - idx * 2),
            fps,
            config: { damping: 14, stiffness: 180 },
          });
          const stateBounce =
            state !== 'default' && state !== 'dim'
              ? spring({
                  frame: stepFrame,
                  fps,
                  config: { damping: 12, stiffness: 200 },
                })
              : 1;
          const activeScale =
            state === 'green'
              ? 1 + 0.08 * Math.sin(Math.min(1, stateBounce) * Math.PI * 0.5)
              : state === 'yellow' || state === 'blue' || state === 'purple' || state === 'orange'
                ? 1 + 0.05 * Math.min(1, stateBounce)
                : state === 'red'
                  ? 1 - 0.04 * Math.min(1, stateBounce)
                  : 1;

          return (
            <div
              key={`${idx}-${val}`}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 10,
                width: layout.boxWidth,
              }}
            >
              <div
                style={{
                  width: layout.boxWidth,
                  height: layout.boxHeight,
                  borderRadius: 20,
                  backgroundColor: palette.bg,
                  border: `3px solid ${palette.border}`,
                  boxShadow: palette.glow,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  position: 'relative',
                  transform: `scale(${mountScale * activeScale})`,
                  opacity: state === 'dim' ? 0.5 : 1,
                  overflow: 'hidden',
                }}
              >
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: layout.boxWidth >= 115 ? 42 : 36,
                    fontWeight: 700,
                    color: palette.text,
                    textDecoration: state === 'red' ? 'line-through' : 'none',
                  }}
                >
                  {val}
                </span>
                {state === 'green' && (
                  <div
                    style={{
                      position: 'absolute',
                      top: 8,
                      right: 10,
                      width: 14,
                      height: 14,
                      borderRadius: '50%',
                      backgroundColor: COLORS.green,
                      boxShadow: `0 0 12px ${COLORS.green}`,
                    }}
                  />
                )}
              </div>
              <span
                style={{
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 20,
                  fontWeight: 500,
                  color: state === 'default' || state === 'dim' ? COLORS.textDim : palette.text,
                }}
              >
                [{idx}]
              </span>
            </div>
          );
        })}
      </div>

      {/* Bottom pointer lane */}
      {bottomPointers.length > 0 && (
        <div
          style={{
            position: 'relative',
            width: containerWidth,
            height: 76,
            marginTop: 6,
          }}
        >
          {bottomPointers.map((ptr, i) => (
            <Pointer
              key={ptr.id}
              pointer={ptr}
              arrayLength={values.length}
              containerWidth={containerWidth}
              stepFrame={stepFrame}
              stackOffset={getStackOffset(bottomPointers, i)}
            />
          ))}
        </div>
      )}

      {/* Expression / sum badge */}
      {expressionBadge && (
        <div
          style={{
            marginTop: 22,
            padding: '14px 28px',
            borderRadius: 16,
            backgroundColor: badgeStyle.bg,
            border: `2px solid ${badgeStyle.border}`,
            color: badgeStyle.text,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 28,
            fontWeight: 700,
            transform: `scale(${0.92 + 0.08 * badgePop})`,
            opacity: Math.min(1, badgePop + 0.25),
            boxShadow: `0 8px 28px rgba(0, 0, 0, 0.35)`,
            textAlign: 'center',
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};

const LegendDot: React.FC<{ color: string; label: string }> = ({ color, label }) => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
    <span
      style={{
        width: 10,
        height: 10,
        borderRadius: '50%',
        backgroundColor: color,
      }}
    />
    <span>{label}</span>
  </span>
);
