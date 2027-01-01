import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { CellState, PointerSpec } from '../types';

export interface GridGraphViewProps {
  values: (number | string)[];
  grid?: (number | string)[][];
  gridVisited?: string[];
  islandsCount?: number;
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  target?: number | string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

function reshapeTo2D(values: (number | string)[]): (number | string)[][] {
  const n = values.length;
  if (n === 0) return [[0]];
  if (n === 6) return [values.slice(0, 3), values.slice(3, 6)];
  if (n === 4) return [values.slice(0, 2), values.slice(2, 4)];
  if (n === 9) return [values.slice(0, 3), values.slice(3, 6), values.slice(6, 9)];
  if (n === 12) return [values.slice(0, 4), values.slice(4, 8), values.slice(8, 12)];
  const cols = Math.ceil(Math.sqrt(n));
  const rows: (number | string)[][] = [];
  for (let i = 0; i < n; i += cols) {
    rows.push(values.slice(i, i + cols));
  }
  return rows;
}

function countConnectedIslands(grid: (number | string)[][]): number {
  const rows = grid.length;
  const cols = grid[0]?.length ?? 0;
  const seen = new Set<string>();
  let count = 0;
  const dfs = (r: number, c: number) => {
    const key = `${r},${c}`;
    if (r < 0 || r >= rows || c < 0 || c >= cols || seen.has(key)) return;
    if (Number(grid[r][c]) !== 1 && String(grid[r][c]) !== '1') return;
    seen.add(key);
    dfs(r - 1, c);
    dfs(r + 1, c);
    dfs(r, c - 1);
    dfs(r, c + 1);
  };
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const k = `${r},${c}`;
      if (!seen.has(k) && (Number(grid[r][c]) === 1 || String(grid[r][c]) === '1')) {
        count += 1;
        dfs(r, c);
      }
    }
  }
  return count;
}

function deriveIslandsCount(
  explicit: number | undefined,
  badge: string | undefined,
  grid: (number | string)[][]
): number {
  if (typeof explicit === 'number' && Number.isFinite(explicit)) return explicit;
  const b = String(badge ?? '');
  const mHash = b.match(/#(\d+)/);
  if (mHash) return Number(mHash[1]);
  const mRet = b.match(/return\s+(\d+)/i);
  if (mRet) return Number(mRet[1]);
  const mCnt = b.match(/islands?\s*=\s*(\d+)/i);
  if (mCnt) return Number(mCnt[1]);
  return countConnectedIslands(grid);
}

export const GridGraphView: React.FC<GridGraphViewProps> = ({
  values,
  grid,
  gridVisited,
  islandsCount,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = '2D GRID GRAPH',
}) => {
  const { fps } = useVideoConfig();
  const matrix = grid && grid.length > 0 ? grid : reshapeTo2D(values);
  const rows = matrix.length;
  const cols = Math.max(1, ...matrix.map((r) => r.length));
  const visitedSet = new Set(gridVisited ?? []);

  const islandNum = deriveIslandsCount(islandsCount, expressionBadge, matrix);
  const wave = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 260 },
  });

  const gap = 14;
  const availW = containerWidth - 110 - (cols - 1) * gap;
  const availH = 260 - (rows - 1) * gap;
  const cellSize = Math.max(64, Math.min(118, Math.floor(Math.min(availW / cols, availH / rows))));

  const activeFlatIdx = pointers[0]?.index ?? -1;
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
      {/* Header row with running islands = N badge */}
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
            backgroundColor: COLORS.greenBg,
            border: `2px solid ${COLORS.green}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 18,
            fontWeight: 800,
            color: '#A7F3D0',
          }}
        >
          islands = {islandNum}
        </span>
      </div>

      {/* 2D Matrix container */}
      <div
        style={{
          width: containerWidth,
          padding: '28px 24px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap,
          boxSizing: 'border-box',
        }}
      >
        {matrix.map((rowVals, r) => (
          <div key={`gr-${r}`} style={{ display: 'flex', flexDirection: 'row', gap }}>
            {rowVals.map((cell, c) => {
              const flatIdx = r * cols + c;
              const isLand = Number(cell) === 1 || String(cell) === '1';
              const rcKey = `${r},${c}`;
              const stepState = cellStates[rcKey] ?? cellStates[String(flatIdx)];
              const isVisited =
                visitedSet.has(rcKey) || stepState === 'green' || stepState === 'blue';
              const isActive =
                flatIdx === activeFlatIdx || stepState === 'yellow' || stepState === 'red';

              // Land: amber/green; Water: dark slate
              let bg = '#0B1220';
              let border = 'rgba(71, 85, 105, 0.45)';
              let textCol = '#64748B';
              let glow = 'none';
              let tag = 'WATER';

              if (isLand) {
                if (stepState === 'blue') {
                  bg = 'rgba(56, 189, 248, 0.24)';
                  border = COLORS.brandBlue;
                  textCol = '#BAE6FD';
                  glow = '0 0 24px rgba(56, 189, 248, 0.4)';
                  tag = 'SUNK';
                } else if (isVisited) {
                  bg = COLORS.greenBg;
                  border = COLORS.green;
                  textCol = '#A7F3D0';
                  glow = '0 0 26px rgba(52, 211, 153, 0.42)';
                  tag = 'VISITED';
                } else if (isActive) {
                  bg = COLORS.yellowBg;
                  border = COLORS.yellow;
                  textCol = '#FEF08A';
                  glow = '0 0 26px rgba(250, 204, 21, 0.4)';
                  tag = 'DFS';
                } else {
                  bg = 'rgba(245, 158, 11, 0.16)';
                  border = 'rgba(251, 191, 36, 0.72)';
                  textCol = '#FDE68A';
                  tag = 'LAND';
                }
              }

              const scale = isActive || (isLand && isVisited) ? 1 + 0.04 * Math.min(1, wave) : 1;

              return (
                <div
                  key={`gc-${r}-${c}`}
                  style={{
                    width: cellSize,
                    height: cellSize,
                    borderRadius: 20,
                    backgroundColor: bg,
                    border: `3px solid ${border}`,
                    boxShadow: glow,
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: 4,
                    transform: `scale(${scale})`,
                    boxSizing: 'border-box',
                  }}
                >
                  <span
                    style={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 34,
                      fontWeight: 800,
                      color: textCol,
                      lineHeight: 1,
                    }}
                  >
                    {cell}
                  </span>
                  <span
                    style={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 12,
                      fontWeight: 700,
                      color: textCol,
                      opacity: 0.85,
                      letterSpacing: '0.06em',
                    }}
                  >
                    {tag}
                  </span>
                </div>
              );
            })}
          </div>
        ))}

        {/* Legend inside card */}
        <div
          style={{
            display: 'flex',
            gap: 22,
            marginTop: 6,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 14,
            color: COLORS.textMuted,
          }}
        >
          <span>
            <Dot color="#FBBF24" /> Land (1)
          </span>
          <span>
            <Dot color={COLORS.green} /> Flood-filled
          </span>
          <span>
            <Dot color="#334155" /> Water (0)
          </span>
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
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};

const Dot: React.FC<{ color: string }> = ({ color }) => (
  <span
    style={{
      display: 'inline-block',
      width: 10,
      height: 10,
      borderRadius: 3,
      backgroundColor: color,
      marginRight: 6,
      verticalAlign: 'middle',
    }}
  />
);
