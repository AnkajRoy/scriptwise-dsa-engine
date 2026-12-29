import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS } from '../constants';
import type { CellState } from '../types';
import type { DpGridSpec } from './types';

export interface DpGridProps {
  spec: DpGridSpec;
  stepFrame: number;
  maxWidth?: number;
  maxHeight?: number;
}

/**
 * Reusable spring-animated 2D DP table for 16:9 long-form videos.
 * Supports row/column labels, highlighted active cell, cellStates ("r,c"),
 * and SVG dependency arrows (up, left, diagonal, or arbitrary lookups).
 */
export const DpGrid: React.FC<DpGridProps> = ({
  spec,
  stepFrame,
  maxWidth = 900,
  maxHeight = 560,
}) => {
  const { fps } = useVideoConfig();

  const rows = spec.values.length;
  const cols = rows > 0 ? Math.max(...spec.values.map((r) => r.length)) : 0;
  if (rows === 0 || cols === 0) return null;

  const hasRowLabels = Boolean(spec.rowLabels && spec.rowLabels.length > 0);
  const hasColLabels = Boolean(spec.colLabels && spec.colLabels.length > 0);

  const labelColWidth = hasRowLabels ? 58 : 0;
  const labelRowHeight = hasColLabels ? 44 : 0;
  const gap = 8;

  const availW = maxWidth - labelColWidth - 48 - gap * Math.max(0, cols - 1);
  const availH =
    maxHeight - labelRowHeight - (spec.formula ? 92 : 34) - 68 - gap * Math.max(0, rows - 1);

  const cellSize = Math.max(
    42,
    Math.min(92, Math.floor(Math.min(availW / cols, availH / rows)))
  );

  const gridWidth = cols * cellSize + (cols - 1) * gap;
  const gridHeight = rows * cellSize + (rows - 1) * gap;
  const svgWidth = gridWidth;
  const svgHeight = gridHeight;

  const cellCenter = (r: number, c: number) => ({
    x: c * (cellSize + gap) + cellSize / 2,
    y: r * (cellSize + gap) + cellSize / 2,
  });

  const enter = spring({
    frame: stepFrame,
    fps,
    config: { damping: 16, stiffness: 150 },
  });

  const arrowProgress = spring({
    frame: Math.max(0, stepFrame - 3),
    fps,
    config: { damping: 18, stiffness: 130 },
  });

  const activeR = spec.activeCell?.[0];
  const activeC = spec.activeCell?.[1];

  return (
    <div
      style={{
        width: '100%',
        maxWidth,
        padding: '22px 24px',
        borderRadius: 24,
        backgroundColor: COLORS.surface,
        border: `1.5px solid ${COLORS.borderStrong}`,
        boxShadow: '0 22px 56px rgba(0, 0, 0, 0.48)',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        transform: `translateY(${(1 - enter) * 18}px)`,
        opacity: Math.min(1, enter + 0.2),
      }}
    >
      {/* Header */}
      <div
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 14,
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 18,
            fontWeight: 700,
            color: COLORS.textMuted,
            letterSpacing: '0.09em',
            textTransform: 'uppercase',
          }}
        >
          {spec.title ?? '2D DP TABLE'}
        </span>
        {spec.activeCell && (
          <span
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 17,
              fontWeight: 700,
              color: COLORS.yellow,
              backgroundColor: COLORS.yellowBg,
              border: `1.5px solid ${COLORS.yellowBorder}`,
              padding: '4px 12px',
              borderRadius: 999,
            }}
          >
            active: dp[{spec.activeCell[0]}][{spec.activeCell[1]}]
          </span>
        )}
      </div>

      {/* Labels + Grid + Dependency Arrows */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-start',
        }}
      >
        {/* Column labels */}
        {hasColLabels && (
          <div
            style={{
              display: 'flex',
              flexDirection: 'row',
              marginLeft: labelColWidth,
              gap,
              marginBottom: 8,
            }}
          >
            {Array.from({ length: cols }).map((_, c) => (
              <div
                key={`col-${c}`}
                style={{
                  width: cellSize,
                  height: labelRowHeight - 8,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: cellSize >= 64 ? 20 : 16,
                  fontWeight: 700,
                  color: activeC === c ? COLORS.brandBlue : COLORS.textMuted,
                }}
              >
                {spec.colLabels?.[c] ?? c}
              </div>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'row' }}>
          {/* Row labels */}
          {hasRowLabels && (
            <div
              style={{
                width: labelColWidth,
                display: 'flex',
                flexDirection: 'column',
                gap,
                paddingRight: 10,
                boxSizing: 'border-box',
              }}
            >
              {Array.from({ length: rows }).map((_, r) => (
                <div
                  key={`row-${r}`}
                  style={{
                    height: cellSize,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'flex-end',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: cellSize >= 64 ? 20 : 16,
                    fontWeight: 700,
                    color: activeR === r ? COLORS.brandBlue : COLORS.textMuted,
                  }}
                >
                  {spec.rowLabels?.[r] ?? r}
                </div>
              ))}
            </div>
          )}

          {/* Relative stage for cells + SVG arrow overlay */}
          <div
            style={{
              position: 'relative',
              width: gridWidth,
              height: gridHeight,
            }}
          >
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap,
              }}
            >
              {spec.values.map((rowVals, r) => (
                <div
                  key={`r-${r}`}
                  style={{
                    display: 'flex',
                    flexDirection: 'row',
                    gap,
                  }}
                >
                  {rowVals.map((val, c) => {
                    const isActive = activeR === r && activeC === c;
                    const rawState = spec.cellStates?.[`${r},${c}`];
                    const state: CellState = rawState ?? (isActive ? 'yellow' : 'default');
                    const palette = CELL_STYLE_MAP[state] ?? CELL_STYLE_MAP.default;
                    const pop = isActive
                      ? 1 + 0.07 * Math.sin(Math.min(1, enter) * Math.PI * 0.5)
                      : 1;

                    return (
                      <div
                        key={`cell-${r}-${c}`}
                        style={{
                          width: cellSize,
                          height: cellSize,
                          borderRadius: Math.max(10, Math.round(cellSize * 0.2)),
                          backgroundColor: palette.bg,
                          border: isActive
                            ? `3.5px solid ${COLORS.yellow}`
                            : `2px solid ${palette.border}`,
                          boxShadow: isActive
                            ? `0 0 28px rgba(250, 204, 21, 0.45)`
                            : palette.glow,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: cellSize >= 70 ? 28 : cellSize >= 56 ? 24 : 18,
                          fontWeight: 700,
                          color: palette.text,
                          opacity: state === 'dim' ? 0.48 : 1,
                          transform: `scale(${pop})`,
                          boxSizing: 'border-box',
                        }}
                      >
                        {val}
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>

            {/* Dependency Arrows SVG overlay */}
            {spec.arrows && spec.arrows.length > 0 && (
              <svg
                width={svgWidth}
                height={svgHeight}
                style={{
                  position: 'absolute',
                  top: 0,
                  left: 0,
                  pointerEvents: 'none',
                  overflow: 'visible',
                }}
              >
                <defs>
                  {spec.arrows.map((arr, idx) => {
                    const color = arr.color ?? '#38BDF8';
                    return (
                      <marker
                        key={`mk-${idx}`}
                        id={`dp-arrow-${idx}`}
                        viewBox="0 0 10 10"
                        refX="8"
                        refY="5"
                        markerWidth="6.5"
                        markerHeight="6.5"
                        orient="auto-start-reverse"
                      >
                        <path d="M 0 0 L 10 5 L 0 10 z" fill={color} />
                      </marker>
                    );
                  })}
                </defs>
                {spec.arrows.map((arr, idx) => {
                  const color = arr.color ?? '#38BDF8';
                  const p1 = cellCenter(arr.from[0], arr.from[1]);
                  const p2 = cellCenter(arr.to[0], arr.to[1]);
                  const dx = p2.x - p1.x;
                  const dy = p2.y - p1.y;
                  const dist = Math.hypot(dx, dy) || 1;
                  const padStart = cellSize * 0.34;
                  const padEnd = cellSize * 0.38;
                  const sx = p1.x + (dx / dist) * padStart;
                  const sy = p1.y + (dy / dist) * padStart;
                  const ex = p2.x - (dx / dist) * padEnd;
                  const ey = p2.y - (dy / dist) * padEnd;
                  const curX = sx + (ex - sx) * Math.min(1, arrowProgress);
                  const curY = sy + (ey - sy) * Math.min(1, arrowProgress);
                  const midX = (sx + ex) / 2;
                  const midY = (sy + ey) / 2;

                  return (
                    <g key={`arrow-${idx}`} opacity={Math.min(1, arrowProgress + 0.15)}>
                      <line
                        x1={sx}
                        y1={sy}
                        x2={curX}
                        y2={curY}
                        stroke={color}
                        strokeWidth={4}
                        strokeLinecap="round"
                        markerEnd={`url(#dp-arrow-${idx})`}
                        style={{ filter: `drop-shadow(0 0 6px ${color}99)` }}
                      />
                      {arr.label && arrowProgress > 0.55 && (
                        <g transform={`translate(${midX}, ${midY - 14})`}>
                          <rect
                            x={-Math.max(26, arr.label.length * 4.8 + 10)}
                            y={-12}
                            width={Math.max(52, arr.label.length * 9.6 + 20)}
                            height={24}
                            rx={12}
                            fill="#07090F"
                            stroke={color}
                            strokeWidth={1.5}
                          />
                          <text
                            textAnchor="middle"
                            dominantBaseline="central"
                            fill={color}
                            fontSize={13}
                            fontWeight={700}
                            fontFamily="'JetBrains Mono', monospace"
                          >
                            {arr.label}
                          </text>
                        </g>
                      )}
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </div>
      </div>

      {/* Optional recurrence formula */}
      {spec.formula && (
        <div
          style={{
            marginTop: 18,
            padding: '10px 22px',
            borderRadius: 14,
            backgroundColor: 'rgba(56, 189, 248, 0.12)',
            border: '1.5px solid rgba(56, 189, 248, 0.5)',
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 20,
            fontWeight: 700,
            color: '#BAE6FD',
            textAlign: 'center',
          }}
        >
          {spec.formula}
        </div>
      )}
    </div>
  );
};
