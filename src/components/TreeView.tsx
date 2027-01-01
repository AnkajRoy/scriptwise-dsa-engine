import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS, SAFE_ZONE } from '../constants';
import type { CellState, PointerSpec, TreeNodeSpec } from '../types';

export interface TreeViewProps {
  values: (number | string)[];
  treeNodes?: TreeNodeSpec[];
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

interface PositionedNode {
  id: number;
  value: number | string;
  depth: number;
  x: number;
  y: number;
  leftId: number | null;
  rightId: number | null;
  state: CellState;
  rangeLabel?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

function buildDefaultTree(
  values: (number | string)[],
  cellStates: Record<string, CellState>,
  isBst: boolean
): TreeNodeSpec[] {
  const n = values.length;
  // Classic 5-node LeetCode tree shape [3, 9, 20, 15, 7] or [5, 1, 7, 4, 8]
  // puts indices 3 and 4 as children of index 2 so right-subtree depth/BST demos are faithful.
  if (n === 5) {
    return [
      { id: 0, value: values[0], left: 1, right: 2, state: cellStates['0'], rangeLabel: isBst ? '(-∞, +∞)' : undefined },
      { id: 1, value: values[1], left: null, right: null, state: cellStates['1'], rangeLabel: isBst ? `(-∞, ${values[0]})` : undefined },
      { id: 2, value: values[2], left: 3, right: 4, state: cellStates['2'], rangeLabel: isBst ? `(${values[0]}, +∞)` : undefined },
      { id: 3, value: values[3], left: null, right: null, state: cellStates['3'], rangeLabel: isBst ? `(${values[0]}, ${values[2]})` : undefined },
      { id: 4, value: values[4], left: null, right: null, state: cellStates['4'], rangeLabel: isBst ? `(${values[2]}, +∞)` : undefined },
    ];
  }

  // General complete binary tree fallback (heap-indexed 2i+1, 2i+2)
  return values.map((val, idx) => {
    const leftIdx = 2 * idx + 1 < n ? 2 * idx + 1 : null;
    const rightIdx = 2 * idx + 2 < n ? 2 * idx + 2 : null;
    return {
      id: idx,
      value: val,
      left: leftIdx,
      right: rightIdx,
      state: cellStates[String(idx)],
    };
  });
}

function computeTreeLayout(
  nodes: TreeNodeSpec[],
  width: number,
  height: number
): PositionedNode[] {
  if (nodes.length === 0) return [];
  const byId = new Map<number, TreeNodeSpec>();
  for (const nd of nodes) byId.set(nd.id, nd);

  const root = nodes[0];
  const depthMap = new Map<number, number>();
  const traverse = (id: number, d: number) => {
    if (depthMap.has(id) || !byId.has(id)) return;
    depthMap.set(id, d);
    const nd = byId.get(id)!;
    if (nd.left !== null && nd.left !== undefined) traverse(nd.left, d + 1);
    if (nd.right !== null && nd.right !== undefined) traverse(nd.right, d + 1);
  };
  traverse(root.id, 0);

  let maxDepth = 0;
  for (const d of depthMap.values()) maxDepth = Math.max(maxDepth, d);

  const padTop = 80;
  const padBottom = 48;
  const usableH = Math.max(120, height - padTop - padBottom);
  const levelGap = maxDepth === 0 ? 0 : usableH / maxDepth;

  const posMap = new Map<number, { x: number; y: number }>();
  const assignPos = (id: number, d: number, xMin: number, xMax: number) => {
    if (!byId.has(id) || posMap.has(id)) return;
    const cx = (xMin + xMax) / 2;
    const cy = padTop + d * levelGap;
    posMap.set(id, { x: cx, y: cy });
    const nd = byId.get(id)!;
    if (nd.left !== null && nd.left !== undefined) assignPos(nd.left, d + 1, xMin, cx);
    if (nd.right !== null && nd.right !== undefined) assignPos(nd.right, d + 1, cx, xMax);
  };
  assignPos(root.id, 0, 64, width - 64);

  return nodes
    .filter((nd) => posMap.has(nd.id))
    .map((nd) => ({
      id: nd.id,
      value: nd.value,
      depth: depthMap.get(nd.id) ?? 0,
      x: posMap.get(nd.id)!.x,
      y: posMap.get(nd.id)!.y,
      leftId: nd.left ?? null,
      rightId: nd.right ?? null,
      state: nd.state ?? 'default',
      rangeLabel: nd.rangeLabel,
    }));
}

export const TreeView: React.FC<TreeViewProps> = ({
  values,
  treeNodes,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'BINARY TREE',
  episodeId = '',
  episodeSubtitle = '',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();

  const metaLower = `${episodeId} ${episodeSubtitle} ${title}`.toLowerCase();
  const isBst = metaLower.includes('bst');
  const isBfs = metaLower.includes('bfs') || metaLower.includes('level');
  const isMaxDepth = metaLower.includes('depth');

  const rawNodes =
    treeNodes && treeNodes.length > 0
      ? treeNodes.map((nd) => ({
          ...nd,
          state: nd.state ?? cellStates[String(nd.id)] ?? 'default',
        }))
      : buildDefaultTree(values, cellStates, isBst);

  const stageHeight = 386;
  const positioned = computeTreeLayout(rawNodes, containerWidth, stageHeight);
  const posById = new Map<number, PositionedNode>();
  for (const p of positioned) posById.set(p.id, p);

  const maxDepthInTree = positioned.reduce((m, nd) => Math.max(m, nd.depth), 0);
  const levelCount = maxDepthInTree + 1;

  // Determine active BFS level wave from highlighted nodes (yellow/green/blue)
  let activeBfsLevel = -1;
  if (isBfs) {
    const activeNodes = positioned.filter(
      (nd) => nd.state === 'yellow' || nd.state === 'green'
    );
    if (activeNodes.length > 0) {
      activeBfsLevel = Math.max(...activeNodes.map((nd) => nd.depth));
    } else if (pointers.length > 0) {
      const pNode = posById.get(pointers[0].index);
      if (pNode) activeBfsLevel = pNode.depth;
    }
  }

  // Animated DFS depth counter for Max Depth
  let activeDepthReadout = levelCount;
  if (isMaxDepth) {
    const badgeMatch = String(expressionBadge ?? '').match(/(\d+)/);
    if (badgeMatch) activeDepthReadout = Number(badgeMatch[1]);
    if (String(expressionBadge ?? '').toLowerCase().includes('leaves')) {
      activeDepthReadout = 1;
    }
  }

  const pulse = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 280 },
  });

  const badgeStyle = TONE_COLORS[expressionTone] ?? TONE_COLORS.neutral;
  const nodeRadius = positioned.length >= 7 ? 31 : 36;

  // Active BFS wave band Y coordinate
  const bfsNodesOnLevel =
    activeBfsLevel >= 0 ? positioned.filter((nd) => nd.depth === activeBfsLevel) : [];
  const bfsBandY = bfsNodesOnLevel.length > 0 ? bfsNodesOnLevel[0].y : 0;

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
          marginBottom: 10,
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

        {/* Contextual mode pill */}
        <span
          style={{
            padding: '5px 14px',
            borderRadius: 999,
            backgroundColor: isBst
              ? 'rgba(129, 140, 248, 0.16)'
              : isBfs
                ? 'rgba(56, 189, 248, 0.16)'
                : 'rgba(52, 211, 153, 0.16)',
            border: `1.5px solid ${
              isBst ? COLORS.brandIndigo : isBfs ? COLORS.brandBlue : COLORS.green
            }`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 16,
            fontWeight: 700,
            color: isBst ? '#C7D2FE' : isBfs ? '#BAE6FD' : '#A7F3D0',
          }}
        >
          {isBst
            ? 'Range Check: (low, high)'
            : isBfs
              ? activeBfsLevel >= 0
                ? `BFS Level ${activeBfsLevel}`
                : 'BFS Wave'
              : `depth = ${activeDepthReadout}`}
        </span>
      </div>

      {/* Tree SVG stage */}
      <div
        style={{
          width: containerWidth,
          height: stageHeight,
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.72)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          position: 'relative',
          overflow: 'hidden',
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
        }}
      >
        <svg
          width={containerWidth}
          height={stageHeight}
          style={{ position: 'absolute', top: 0, left: 0 }}
        >
          {/* Horizontal level-wave highlight (BFS) */}
          {isBfs && activeBfsLevel >= 0 && (
            <g>
              <rect
                x={28}
                y={bfsBandY - 46}
                width={containerWidth - 56}
                height={92}
                rx={22}
                fill="rgba(56, 189, 248, 0.12)"
                stroke="rgba(56, 189, 248, 0.55)"
                strokeWidth={2}
                strokeDasharray="10 6"
              />
              <text
                x={46}
                y={bfsBandY + 5}
                fill="#7DD3FC"
                fontSize={16}
                fontWeight={800}
                fontFamily="'JetBrains Mono', monospace"
              >
                L{activeBfsLevel}
              </text>
            </g>
          )}

          {/* Faint depth ruler lines for Max Depth */}
          {isMaxDepth &&
            Array.from({ length: levelCount }).map((_, lv) => {
              const sample = positioned.find((nd) => nd.depth === lv);
              if (!sample) return null;
              return (
                <g key={`depth-${lv}`}>
                  <line
                    x1={28}
                    y1={sample.y}
                    x2={containerWidth - 28}
                    y2={sample.y}
                    stroke="rgba(148, 163, 184, 0.12)"
                    strokeWidth={1.5}
                    strokeDasharray="6 6"
                  />
                  <text
                    x={38}
                    y={sample.y - 8}
                    fill="#64748B"
                    fontSize={14}
                    fontWeight={700}
                    fontFamily="'JetBrains Mono', monospace"
                  >
                    d={lv + 1}
                  </text>
                </g>
              );
            })}

          {/* Parent-to-child edges */}
          {positioned.map((nd) => {
            const children = [nd.leftId, nd.rightId].filter(
              (cid): cid is number => cid !== null && posById.has(cid)
            );
            return children.map((cid) => {
              const child = posById.get(cid)!;
              const edgeActive =
                (nd.state === 'green' && child.state === 'green') ||
                (nd.state === 'yellow' && child.state === 'yellow');
              const edgeInvalid = child.state === 'red';
              const stroke = edgeInvalid
                ? COLORS.red
                : edgeActive
                  ? child.state === 'green'
                    ? COLORS.green
                    : COLORS.yellow
                  : 'rgba(148, 163, 184, 0.42)';
              return (
                <line
                  key={`edge-${nd.id}-${cid}`}
                  x1={nd.x}
                  y1={nd.y}
                  x2={child.x}
                  y2={child.y}
                  stroke={stroke}
                  strokeWidth={edgeActive || edgeInvalid ? 5 : 3.5}
                  strokeLinecap="round"
                />
              );
            });
          })}
        </svg>

        {/* Nodes rendered as crisp HTML pills on exact SVG coords (frame-0 visible) */}
        {positioned.map((nd) => {
          const palette = CELL_STYLE_MAP[nd.state] ?? CELL_STYLE_MAP.default;
          const isHot = nd.state === 'yellow' || nd.state === 'green' || nd.state === 'red';
          const scale = isHot ? 1 + 0.06 * Math.min(1, pulse) : 1;
          const ptrHere = pointers.find((p) => p.index === nd.id);

          return (
            <div
              key={`tn-${nd.id}`}
              style={{
                position: 'absolute',
                left: nd.x,
                top: nd.y,
                transform: `translate(-50%, -50%) scale(${scale})`,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
              }}
            >
              {/* BST valid range pill above node */}
              {isBst && nd.rangeLabel && (
                <div
                  style={{
                    position: 'absolute',
                    bottom: nodeRadius * 2 + 8,
                    padding: '3px 10px',
                    borderRadius: 999,
                    backgroundColor:
                      nd.state === 'red'
                        ? 'rgba(248, 113, 113, 0.22)'
                        : 'rgba(15, 23, 42, 0.92)',
                    border: `1.5px solid ${
                      nd.state === 'red' ? COLORS.red : 'rgba(148, 163, 184, 0.45)'
                    }`,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 13,
                    fontWeight: 700,
                    color: nd.state === 'red' ? '#FECACA' : '#CBD5E1',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {nd.rangeLabel}
                </div>
              )}

              {/* Pointer pill (if not colliding with BST range pill) */}
              {ptrHere && !isBst && sceneKind !== 'summary' && (
                <div
                  style={{
                    position: 'absolute',
                    bottom: nodeRadius * 2 + 6,
                    padding: '3px 10px',
                    borderRadius: 999,
                    backgroundColor: `${ptrHere.color ?? COLORS.yellow}26`,
                    border: `1.5px solid ${ptrHere.color ?? COLORS.yellow}`,
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 13,
                    fontWeight: 800,
                    color: ptrHere.color ?? COLORS.yellow,
                    whiteSpace: 'nowrap',
                  }}
                >
                  {ptrHere.label}
                </div>
              )}

              {/* Tree node circle (opaque dark backing hides SVG edges cleanly) */}
              <div
                style={{
                  width: nodeRadius * 2,
                  height: nodeRadius * 2,
                  borderRadius: '50%',
                  backgroundColor: '#0D1117',
                  boxShadow:
                    nd.state !== 'default'
                      ? palette.glow
                      : '0 8px 20px rgba(0, 0, 0, 0.4)',
                }}
              >
                <div
                  style={{
                    width: nodeRadius * 2,
                    height: nodeRadius * 2,
                    borderRadius: '50%',
                    backgroundColor: palette.bg,
                    border: `3.5px solid ${palette.border}`,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: String(nd.value).length > 2 ? 22 : 28,
                    fontWeight: 800,
                    color: palette.text,
                    boxSizing: 'border-box',
                  }}
                >
                  {nd.value}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Expression badge */}
      {expressionBadge && (
        <div
          style={{
            marginTop: 16,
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
