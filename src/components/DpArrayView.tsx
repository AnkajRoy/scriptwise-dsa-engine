import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS, SAFE_ZONE } from '../constants';
import type { CellState, DpArrowSpec, PointerSpec } from '../types';

export interface DpArrayViewProps {
  values: (number | string)[];
  dpValues?: (number | string)[];
  dpArrows?: DpArrowSpec[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  episodeId?: string;
  episodeSubtitle?: string;
  sceneKind?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

function parseInlineList(raw: string): (number | string)[] {
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter((s) => s.length > 0 && s !== '...' && s !== '…')
    .map((s) => (Number.isNaN(Number(s)) ? s : Number(s)));
}

function deriveDisplayDp(
  values: (number | string)[],
  explicitDp: (number | string)[] | undefined,
  badge: string | undefined,
  episodeId: string,
  sceneKind: string,
  cellStates: Record<string, CellState>
): { dp: (number | string)[]; showInputRef: boolean } {
  const n = values.length;
  if (explicitDp && explicitDp.length > 0) {
    return { dp: explicitDp, showInputRef: true };
  }

  const b = String(badge ?? '');
  const idLower = episodeId.toLowerCase();

  // Check if badge explicitly shows dp[start..end] = [...]
  const rangeMatch = b.match(/dp\s*\[\s*(\d+)\s*\.\.\s*(\d+)\s*\]\s*=\s*\[([^\]]+)\]/i);
  if (rangeMatch) {
    const start = Number(rangeMatch[1]);
    const list = parseInlineList(rangeMatch[3]);
    const dp: (number | string)[] = values.map((v, i) => {
      if (sceneKind === 'summary') return v;
      if (cellStates[String(i)] === 'dim') return '?';
      return v;
    });
    list.forEach((val, offset) => {
      if (start + offset < dp.length) dp[start + offset] = val;
    });
    return { dp, showInputRef: false };
  }

  // Check if badge explicitly shows dp = [...]
  const fullMatch = b.match(/dp\s*=\s*\[([^\]]+)\]/i);
  if (fullMatch) {
    const list = parseInlineList(fullMatch[1]);
    const differsFromInput =
      idLower.includes('robber') || idLower.includes('lis') || idLower.includes('increasing');
    const dp: (number | string)[] = values.map((v, i) => {
      if (i < list.length) return list[i];
      if (differsFromInput) return '?';
      return cellStates[String(i)] === 'dim' && sceneKind === 'optimal' ? '?' : v;
    });
    return { dp, showInputRef: differsFromInput };
  }

  // Special finale summary values for known DP episodes when badge summarizes result
  if (idLower.includes('robber') && n === 5) {
    const nums = values.map(Number);
    if (nums.every((x) => !Number.isNaN(x))) {
      const dp: number[] = [];
      for (let i = 0; i < n; i++) {
        const take = nums[i] + (i >= 2 ? dp[i - 2] : 0);
        const skip = i >= 1 ? dp[i - 1] : 0;
        dp.push(Math.max(take, skip));
      }
      if (sceneKind === 'optimal' || sceneKind === 'summary') {
        return { dp, showInputRef: true };
      }
    }
  }

  if ((idLower.includes('lis') || idLower.includes('increasing')) && n === 6) {
    const nums = values.map(Number);
    if (nums.every((x) => !Number.isNaN(x))) {
      const dp = new Array<number>(n).fill(1);
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < i; j++) {
          if (nums[j] < nums[i]) dp[i] = Math.max(dp[i], dp[j] + 1);
        }
      }
      if (sceneKind === 'optimal' || sceneKind === 'summary') {
        return { dp, showInputRef: true };
      }
    }
  }

  // Default: render values directly (dim cells stay visible or '?' if optimal trace)
  const dp = values.map((v, i) => {
    if (sceneKind === 'optimal' && cellStates[String(i)] === 'dim' && !idLower.includes('stairs')) {
      return '?';
    }
    return v;
  });
  return { dp, showInputRef: false };
}

function deriveArrows(
  explicitArrows: DpArrowSpec[] | undefined,
  n: number,
  cellStates: Record<string, CellState>,
  pointers: PointerSpec[],
  episodeId: string,
  sceneKind: string
): DpArrowSpec[] {
  if (explicitArrows && explicitArrows.length > 0) return explicitArrows;
  if (sceneKind === 'hook' || sceneKind === 'brute_force' || n < 2) return [];

  const idLower = episodeId.toLowerCase();

  // Determine target index from pointers or rightmost yellow/green cell
  let targetIdx = -1;
  if (pointers.length > 0) {
    const candidate = pointers[pointers.length - 1].index;
    if (candidate >= 0 && candidate < n) targetIdx = candidate;
  }
  if (targetIdx < 0) {
    for (let i = n - 1; i >= 0; i--) {
      if (cellStates[String(i)] === 'yellow' || cellStates[String(i)] === 'green') {
        targetIdx = i;
        break;
      }
    }
  }
  if (targetIdx < 1) return [];

  if (idLower.includes('coin')) {
    const fromIdx = pointers.length >= 2 ? pointers[0].index : Math.max(0, targetIdx - 3);
    if (fromIdx < targetIdx) {
      return [{ from: fromIdx, to: targetIdx, label: `+1 coin`, color: COLORS.green }];
    }
  }

  if (idLower.includes('lis') || idLower.includes('increasing')) {
    const fromIdx = pointers.length >= 2 ? pointers[0].index : Math.max(0, targetIdx - 2);
    if (fromIdx < targetIdx) {
      return [{ from: fromIdx, to: targetIdx, label: `dp[j]+1`, color: COLORS.yellow }];
    }
  }

  if (idLower.includes('robber')) {
    const arrows: DpArrowSpec[] = [];
    if (targetIdx >= 2) {
      arrows.push({ from: targetIdx - 2, to: targetIdx, label: `pick`, color: COLORS.green });
    }
    if (targetIdx >= 1) {
      arrows.push({ from: targetIdx - 1, to: targetIdx, label: `skip`, color: COLORS.brandBlue });
    }
    return arrows;
  }

  // Standard 1D recurrence (Climbing Stairs / Fibonacci)
  const arrows: DpArrowSpec[] = [];
  if (targetIdx >= 2) {
    arrows.push({ from: targetIdx - 2, to: targetIdx, label: `i-2`, color: COLORS.brandBlue });
  }
  if (targetIdx >= 1) {
    arrows.push({ from: targetIdx - 1, to: targetIdx, label: `i-1`, color: COLORS.yellow });
  }
  return arrows;
}

export const DpArrayView: React.FC<DpArrayViewProps> = ({
  values,
  dpValues,
  dpArrows,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'DP TABLE',
  episodeId = '',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();
  const n = Math.max(1, values.length);

  const { dp, showInputRef } = deriveDisplayDp(
    values,
    dpValues,
    expressionBadge,
    episodeId,
    sceneKind,
    cellStates
  );
  const arrows = deriveArrows(dpArrows, n, cellStates, pointers, episodeId, sceneKind);

  const reveal = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 290 },
  });

  const padX = 32;
  const gap = n >= 7 ? 10 : 14;
  const innerW = containerWidth - padX * 2;
  const cellW = Math.min(118, Math.floor((innerW - gap * (n - 1)) / n));
  const cellH = Math.min(98, Math.max(76, cellW - 8));
  const rowTotalW = cellW * n + gap * (n - 1);
  const rowStartX = (containerWidth - rowTotalW) / 2;

  const arrowAreaH = arrows.length > 0 ? 86 : 32;
  const cellCenterX = (i: number) => rowStartX + i * (cellW + gap) + cellW / 2;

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
            backgroundColor: 'rgba(129, 140, 248, 0.16)',
            border: `1.5px solid ${COLORS.brandIndigo}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 15,
            fontWeight: 700,
            color: '#C7D2FE',
          }}
        >
          {arrows.length > 0 ? 'STATE TRANSITION' : '1D DP ARRAY'}
        </span>
      </div>

      {/* Main DP stage card */}
      <div
        style={{
          width: containerWidth,
          padding: '18px 0 24px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          boxSizing: 'border-box',
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        {/* Optional subtle input reference row (e.g. House Robber / LIS) */}
        {showInputRef && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap,
              marginBottom: 6,
            }}
          >
            {values.map((v, idx) => (
              <div
                key={`ref-${idx}`}
                style={{
                  width: cellW,
                  textAlign: 'center',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 15,
                  fontWeight: 600,
                  color: '#64748B',
                }}
              >
                a[{idx}]={v}
              </div>
            ))}
          </div>
        )}

        {/* Curved SVG dependency arrows */}
        <svg
          width={containerWidth}
          height={arrowAreaH}
          style={{ display: 'block', overflow: 'visible' }}
        >
          <defs>
            {arrows.map((ar, idx) => (
              <marker
                key={`dpm-${idx}`}
                id={`dp-arrow-${idx}`}
                markerWidth="9"
                markerHeight="9"
                refX="7"
                refY="4.5"
                orient="auto"
              >
                <path d="M0,0 L9,4.5 L0,9 z" fill={ar.color ?? COLORS.yellow} />
              </marker>
            ))}
          </defs>
          {arrows.map((ar, idx) => {
            if (ar.from < 0 || ar.from >= n || ar.to < 0 || ar.to >= n) return null;
            const x1 = cellCenterX(ar.from);
            const x2 = cellCenterX(ar.to);
            const yBase = arrowAreaH - 6;
            const span = Math.abs(x2 - x1);
            const arcLift = Math.min(72, 30 + span * 0.22 + (idx % 2) * 14);
            const cx = (x1 + x2) / 2;
            const cy = Math.max(10, yBase - arcLift);
            const col = ar.color ?? COLORS.yellow;

            return (
              <g key={`dpa-${idx}`} opacity={0.4 + 0.6 * Math.min(1, reveal)}>
                <path
                  d={`M ${x1} ${yBase} Q ${cx} ${cy} ${x2} ${yBase}`}
                  fill="none"
                  stroke={col}
                  strokeWidth={3.5}
                  strokeLinecap="round"
                  markerEnd={`url(#dp-arrow-${idx})`}
                />
                {ar.label && (
                  <g>
                    <rect
                      x={cx - 32}
                      y={cy - 4}
                      width={64}
                      height={22}
                      rx={11}
                      fill="#0F172A"
                      stroke={col}
                      strokeWidth={1.5}
                    />
                    <text
                      x={cx}
                      y={cy + 11}
                      textAnchor="middle"
                      fill={col}
                      fontSize={12}
                      fontWeight={800}
                      fontFamily="'JetBrains Mono', monospace"
                    >
                      {ar.label}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>

        {/* DP Cells row */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'row',
            alignItems: 'center',
            gap,
          }}
        >
          {dp.map((val, idx) => {
            const st = cellStates[String(idx)] ?? 'default';
            const isUnknown = val === '?';
            const palette = isUnknown
              ? { bg: 'rgba(15, 23, 42, 0.72)', border: 'rgba(71, 85, 105, 0.55)', text: '#64748B', glow: 'none' }
              : CELL_STYLE_MAP[st] ?? CELL_STYLE_MAP.default;
            const isActive = st === 'yellow' || st === 'green';
            const scale = isActive ? 1 + 0.05 * Math.min(1, reveal) : 1;

            return (
              <div
                key={`dpc-${idx}`}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 8,
                }}
              >
                <div
                  style={{
                    width: cellW,
                    height: cellH,
                    borderRadius: 18,
                    backgroundColor: palette.bg,
                    border: `3px ${isUnknown ? 'dashed' : 'solid'} ${palette.border}`,
                    boxShadow: isActive ? palette.glow : 'none',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: String(val).length > 3 ? 24 : 34,
                    fontWeight: 800,
                    color: palette.text,
                    transform: `scale(${scale})`,
                    boxSizing: 'border-box',
                  }}
                >
                  {val}
                </div>
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 14,
                    fontWeight: 700,
                    color: isActive ? palette.border : '#64748B',
                  }}
                >
                  dp[{idx}]
                </span>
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
