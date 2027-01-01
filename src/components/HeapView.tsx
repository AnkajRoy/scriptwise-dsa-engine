import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS, SAFE_ZONE } from '../constants';
import type { CellState } from '../types';

export interface HeapViewProps {
  values: (number | string)[];
  heapItems?: (number | string)[];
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

function buildMinHeap(nums: (number | string)[]): (number | string)[] {
  const arr = [...nums];
  arr.sort((a, b) => Number(a) - Number(b));
  // Sorted ascending array satisfies the min-heap invariant (parent <= children).
  return arr;
}

function parseHeapFromBadge(badge: string | undefined): (number | string)[] | null {
  const m = String(badge ?? '').match(/heap\s*=\s*\[([^\]]+)\]/i);
  if (!m) return null;
  const parsed = m[1]
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
    .map((s) => (Number.isNaN(Number(s)) ? s : Number(s)));
  return parsed.length > 0 ? parsed : null;
}

export const HeapView: React.FC<HeapViewProps> = ({
  values,
  heapItems,
  cellStates = {},
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'MIN-HEAP',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();
  const parsedFromBadge = parseHeapFromBadge(expressionBadge);
  const rawHeap =
    heapItems && heapItems.length > 0
      ? heapItems
      : parsedFromBadge ?? values.slice(0, 6);
  const heap = buildMinHeap(rawHeap);

  const pulse = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 280 },
  });

  const stageHeight = 320;
  const n = heap.length;
  const maxDepth = n <= 1 ? 0 : n <= 3 ? 1 : 2;
  const padTop = 76;
  const padBottom = 50;
  const levelGap = maxDepth === 0 ? 0 : (stageHeight - padTop - padBottom) / maxDepth;

  const coords: { x: number; y: number; depth: number }[] = heap.map((_, idx) => {
    const depth = idx === 0 ? 0 : idx <= 2 ? 1 : 2;
    const levelStart = (1 << depth) - 1;
    const posInLevel = idx - levelStart;
    const levelWidth = 1 << depth;
    const usableW = containerWidth - 160;
    const x = 80 + ((posInLevel + 0.5) / levelWidth) * usableW;
    const y = padTop + depth * levelGap;
    return { x, y, depth };
  });

  const badgeStyle = TONE_COLORS[expressionTone] ?? TONE_COLORS.neutral;
  const radius = n >= 5 ? 32 : 38;

  return (
    <div
      style={{
        width: containerWidth,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      {/* Header row with min top pill */}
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
            backgroundColor: COLORS.greenBg,
            border: `2px solid ${COLORS.green}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 16,
            fontWeight: 800,
            color: '#A7F3D0',
          }}
        >
          min top = {heap[0] ?? '∅'}
        </span>
      </div>

      {/* Heap tree container */}
      <div
        style={{
          width: containerWidth,
          height: stageHeight,
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          position: 'relative',
          overflow: 'hidden',
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
        }}
      >
        <svg width={containerWidth} height={stageHeight} style={{ position: 'absolute', top: 0, left: 0 }}>
          {heap.map((_, idx) => {
            const left = 2 * idx + 1;
            const right = 2 * idx + 2;
            return [left, right]
              .filter((c) => c < n)
              .map((c) => (
                <line
                  key={`he-${idx}-${c}`}
                  x1={coords[idx].x}
                  y1={coords[idx].y}
                  x2={coords[c].x}
                  y2={coords[c].y}
                  stroke={idx === 0 ? 'rgba(52, 211, 153, 0.65)' : 'rgba(148, 163, 184, 0.4)'}
                  strokeWidth={idx === 0 ? 4.5 : 3.5}
                />
              ));
          })}
        </svg>

        {heap.map((val, idx) => {
          const isRoot = idx === 0;
          const st: CellState = isRoot
            ? sceneKind === 'summary' || expressionTone === 'green'
              ? 'green'
              : 'yellow'
            : cellStates[String(idx)] ?? 'blue';
          const palette = CELL_STYLE_MAP[st] ?? CELL_STYLE_MAP.default;
          const scale = isRoot ? 1 + 0.06 * Math.min(1, pulse) : 1;

          return (
            <div
              key={`hn-${idx}-${val}`}
              style={{
                position: 'absolute',
                left: coords[idx].x,
                top: coords[idx].y,
                transform: `translate(-50%, -50%) scale(${scale})`,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
              }}
            >
              {isRoot && (
                <div
                  style={{
                    position: 'absolute',
                    bottom: radius * 2 + 6,
                    padding: '3px 10px',
                    borderRadius: 999,
                    backgroundColor: COLORS.greenBg,
                    border: `1.5px solid ${COLORS.green}`,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 13,
                    fontWeight: 800,
                    color: '#A7F3D0',
                    whiteSpace: 'nowrap',
                  }}
                >
                  MIN TOP
                </div>
              )}
              <div
                style={{
                  width: radius * 2,
                  height: radius * 2,
                  borderRadius: '50%',
                  backgroundColor: '#0D1117',
                  boxShadow: isRoot ? palette.glow : 'none',
                }}
              >
                <div
                  style={{
                    width: radius * 2,
                    height: radius * 2,
                    borderRadius: '50%',
                    backgroundColor: palette.bg,
                    border: `3.5px solid ${palette.border}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 28,
                    fontWeight: 800,
                    color: palette.text,
                    boxSizing: 'border-box',
                  }}
                >
                  {val}
                </div>
              </div>
            </div>
          );
        })}
      </div>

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
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};
