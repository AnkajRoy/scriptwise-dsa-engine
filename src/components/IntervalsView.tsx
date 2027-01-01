import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { CellState, IntervalSpec } from '../types';

export interface IntervalsViewProps {
  values: (number | string)[];
  intervals?: IntervalSpec[];
  cellStates?: Record<string, CellState>;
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

function parseIntervalString(raw: number | string): [number, number] | null {
  const m = String(raw).match(/(-?\d+)\s*,\s*(-?\d+)/);
  if (!m) return null;
  return [Number(m[1]), Number(m[2])];
}

function mergeIntervalsList(list: IntervalSpec[]): IntervalSpec[] {
  if (list.length === 0) return [];
  const sorted = [...list].sort((a, b) => a.start - b.start);
  const out: IntervalSpec[] = [{ ...sorted[0], state: 'green' }];
  for (let i = 1; i < sorted.length; i++) {
    const cur = sorted[i];
    const last = out[out.length - 1];
    if (cur.start <= last.end) {
      last.end = Math.max(last.end, cur.end);
      last.label = `[${last.start},${last.end}]`;
      last.state = 'green';
    } else {
      out.push({ ...cur, state: 'green' });
    }
  }
  return out;
}

export const IntervalsView: React.FC<IntervalsViewProps> = ({
  values,
  intervals,
  cellStates = {},
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'INTERVAL TIMELINE',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();

  const parsed: IntervalSpec[] =
    intervals && intervals.length > 0
      ? intervals.map((iv, idx) => ({
          ...iv,
          label: iv.label ?? `[${iv.start},${iv.end}]`,
          state: iv.state ?? cellStates[String(idx)] ?? 'default',
        }))
      : values
          .map((v, idx): IntervalSpec | null => {
            const pair = parseIntervalString(v);
            if (!pair) return null;
            return {
              start: pair[0],
              end: pair[1],
              label: `[${pair[0]},${pair[1]}]`,
              state: cellStates[String(idx)] ?? 'default',
            };
          })
          .filter((x): x is IntervalSpec => x !== null);

  const safeList: IntervalSpec[] =
    parsed.length > 0
      ? parsed
      : [
          { start: 1, end: 3, label: '[1,3]', state: 'yellow' },
          { start: 2, end: 6, label: '[2,6]', state: 'yellow' },
        ];

  const minVal = Math.min(0, ...safeList.map((iv) => iv.start));
  const maxVal = Math.max(10, ...safeList.map((iv) => iv.end));
  const span = Math.max(1, maxVal - minVal);

  const badgeLower = String(expressionBadge ?? '').toLowerCase();
  const hasMergedSignal =
    sceneKind === 'summary' ||
    badgeLower.includes('merged') ||
    badgeLower.includes('append') ||
    badgeLower.includes('[[1,6]');

  // Check pairwise overlaps in input
  const overlappingIdx = new Set<number>();
  for (let i = 0; i < safeList.length; i++) {
    for (let j = i + 1; j < safeList.length; j++) {
      if (safeList[i].start <= safeList[j].end && safeList[j].start <= safeList[i].end) {
        overlappingIdx.add(i);
        overlappingIdx.add(j);
      }
    }
  }

  // Merged output bars (progressively revealed on optimal steps)
  const allMerged = mergeIntervalsList(safeList);
  const showMergedRow = hasMergedSignal;
  const visibleMerged =
    sceneKind === 'summary' || badgeLower.includes('15,18')
      ? allMerged
      : badgeLower.includes('8,10') || badgeLower.includes('append')
        ? allMerged.slice(0, 2)
        : allMerged.slice(0, 1);

  const mergeAnim = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 280 },
  });

  const padLeft = 42;
  const padRight = 42;
  const trackW = containerWidth - padLeft - padRight;
  const toX = (val: number) => padLeft + ((val - minVal) / span) * trackW;

  const tickStep = span <= 10 ? 1 : span <= 20 ? 2 : Math.ceil(span / 8);
  const ticks: number[] = [];
  for (let t = minVal; t <= maxVal; t += tickStep) ticks.push(t);
  if (ticks[ticks.length - 1] !== maxVal) ticks.push(maxVal);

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
      {/* Header row */}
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
            padding: '5px 14px',
            borderRadius: 999,
            backgroundColor: showMergedRow ? COLORS.greenBg : COLORS.yellowBg,
            border: `1.5px solid ${showMergedRow ? COLORS.green : COLORS.yellow}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 15,
            fontWeight: 800,
            color: showMergedRow ? '#A7F3D0' : '#FEF08A',
          }}
        >
          {showMergedRow
            ? `${visibleMerged.length} merged`
            : `${overlappingIdx.size} overlapping`}
        </span>
      </div>

      {/* Timeline container */}
      <div
        style={{
          width: containerWidth,
          padding: '22px 0 26px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          position: 'relative',
          boxSizing: 'border-box',
          overflow: 'hidden',
        }}
      >
        {/* Row label: INPUT */}
        <div
          style={{
            paddingLeft: padLeft,
            marginBottom: 8,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 13,
            fontWeight: 700,
            color: '#64748B',
            letterSpacing: '0.08em',
          }}
        >
          SORTED INTERVALS
        </div>

        {/* Input intervals stacked on shared number line */}
        <div style={{ position: 'relative', width: containerWidth, height: safeList.length * 44 + 6 }}>
          {/* Vertical faint gridlines */}
          {ticks.map((tk) => (
            <div
              key={`gl-${tk}`}
              style={{
                position: 'absolute',
                left: toX(tk),
                top: 0,
                bottom: 0,
                width: 1,
                backgroundColor: 'rgba(148, 163, 184, 0.12)',
              }}
            />
          ))}

          {safeList.map((iv, idx) => {
            const x1 = toX(iv.start);
            const x2 = toX(iv.end);
            const w = Math.max(46, x2 - x1);
            const isOverlap = overlappingIdx.has(idx);
            const st = iv.state ?? 'default';

            let bg = 'rgba(56, 189, 248, 0.2)';
            let border = 'rgba(56, 189, 248, 0.7)';
            let textCol = '#BAE6FD';

            if (st === 'red') {
              bg = COLORS.redBg;
              border = COLORS.red;
              textCol = '#FECACA';
            } else if (isOverlap && !showMergedRow) {
              bg = COLORS.yellowBg;
              border = COLORS.yellow;
              textCol = '#FEF08A';
            } else if (isOverlap && showMergedRow) {
              bg = 'rgba(250, 204, 21, 0.2)';
              border = COLORS.yellow;
              textCol = '#FEF08A';
            } else if (st === 'green') {
              bg = COLORS.greenBg;
              border = COLORS.green;
              textCol = '#A7F3D0';
            }

            return (
              <div
                key={`iv-${idx}`}
                style={{
                  position: 'absolute',
                  left: x1,
                  top: idx * 44,
                  width: w,
                  height: 34,
                  borderRadius: 12,
                  backgroundColor: bg,
                  border: `2.5px solid ${border}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 16,
                  fontWeight: 800,
                  color: textCol,
                  boxSizing: 'border-box',
                  opacity: showMergedRow && isOverlap ? 0.65 : 1,
                }}
              >
                {iv.label}
              </div>
            );
          })}
        </div>

        {/* Merged output track */}
        {showMergedRow && (
          <div style={{ marginTop: 14 }}>
            <div
              style={{
                paddingLeft: padLeft,
                marginBottom: 8,
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 13,
                fontWeight: 700,
                color: COLORS.green,
                letterSpacing: '0.08em',
              }}
            >
              MERGED RESULT ✓
            </div>
            <div style={{ position: 'relative', width: containerWidth, height: 42 }}>
              {visibleMerged.map((mv, idx) => {
                const x1 = toX(mv.start);
                const x2 = toX(mv.end);
                const targetW = Math.max(54, x2 - x1);
                const animW = targetW * (0.35 + 0.65 * Math.min(1, mergeAnim));
                return (
                  <div
                    key={`mv-${idx}`}
                    style={{
                      position: 'absolute',
                      left: x1,
                      top: 0,
                      width: animW,
                      height: 40,
                      borderRadius: 14,
                      backgroundColor: COLORS.greenBg,
                      border: `3px solid ${COLORS.green}`,
                      boxShadow: '0 0 24px rgba(52, 211, 153, 0.35)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 18,
                      fontWeight: 800,
                      color: '#A7F3D0',
                      boxSizing: 'border-box',
                      overflow: 'hidden',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {mv.label}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Number-line X-axis */}
        <div style={{ position: 'relative', width: containerWidth, height: 28, marginTop: 14 }}>
          <div
            style={{
              position: 'absolute',
              left: padLeft,
              right: padRight,
              top: 0,
              height: 2,
              backgroundColor: 'rgba(148, 163, 184, 0.45)',
            }}
          />
          {ticks.map((tk) => (
            <div
              key={`tk-${tk}`}
              style={{
                position: 'absolute',
                left: toX(tk),
                top: 0,
                transform: 'translateX(-50%)',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
              }}
            >
              <div style={{ width: 2, height: 7, backgroundColor: '#94A3B8' }} />
              <span
                style={{
                  marginTop: 2,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 13,
                  fontWeight: 700,
                  color: '#94A3B8',
                }}
              >
                {tk}
              </span>
            </div>
          ))}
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
