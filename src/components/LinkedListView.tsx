import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS, SAFE_ZONE } from '../constants';
import type { CellState, PointerSpec } from '../types';

export interface LinkedListViewProps {
  values: (number | string)[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  nullLabel?: string;
  /** Optional explicit per-edge arrow direction (length = values.length - 1). */
  arrowDirections?: ('right' | 'left' | 'none')[];
  /** Optional number of nodes from the left already reversed (edges pointing left). */
  reversedCount?: number;
  /** Show a subtle dashed cycle return arc when tail connects back to an earlier node. */
  isCycle?: boolean;
  /** Hint for reverse-list episodes so mid-reversal steps flip arrows automatically. */
  isReverseEpisode?: boolean;
  /** Scene/step hint so hook/brute_force stay forward while trace/summary flip cleanly. */
  sceneKind?: string;
  /** Optional dual-list merge mode props (e.g. Day 22 Merge Two Sorted Lists). */
  list1?: (number | string)[];
  list2?: (number | string)[];
  isMerge?: boolean;
  stepId?: string;
  stepDurationInFrames?: number;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

/**
 * Helper used by ScriptWiseShort to auto-detect Linked List episodes
 * (Day 20 Reverse Linked List, Day 21 Cycle Detection, Day 22 Merge Two Sorted Lists,
 * or any episode/step with visualType === 'linked_list').
 */
export function isLinkedListEpisode(
  episode: { id?: string; title?: string; subtitle?: string; visualType?: string },
  step?: { visualType?: string }
): boolean {
  if (step?.visualType) {
    return step.visualType === 'linked_list';
  }
  if (episode.visualType) {
    return episode.visualType === 'linked_list';
  }
  const haystack = `${episode.id ?? ''} ${episode.title ?? ''} ${episode.subtitle ?? ''}`.toLowerCase();
  return (
    haystack.includes('linked_list') ||
    haystack.includes('linked list') ||
    haystack.includes('cycle_detection') ||
    haystack.includes('merge_two_sorted')
  );
}

interface ResolvedEdgeState {
  leftNullActive: boolean;
  rightNullActive: boolean;
  edges: ('right' | 'left' | 'broken')[];
  allFlipped: boolean;
}

function resolveLinkDirections(
  count: number,
  arrowDirections: ('right' | 'left' | 'none')[] | undefined,
  reversedCount: number | undefined,
  isReverseEpisode: boolean,
  sceneKind: string,
  expressionBadge: string | undefined,
  pointers: PointerSpec[]
): ResolvedEdgeState {
  const numEdges = Math.max(0, count - 1);

  if (Array.isArray(arrowDirections) && arrowDirections.length >= numEdges) {
    const mapped = arrowDirections
      .slice(0, numEdges)
      .map((d) => (d === 'none' ? 'broken' : d));
    const allLeft = numEdges > 0 && mapped.every((d) => d === 'left');
    const firstLeft = mapped[0] === 'left';
    return {
      leftNullActive: allLeft || firstLeft,
      rightNullActive: !allLeft,
      edges: mapped,
      allFlipped: allLeft,
    };
  }

  if (typeof reversedCount === 'number' && reversedCount > 0) {
    const rc = Math.min(count, Math.max(0, Math.floor(reversedCount)));
    const edges: ('right' | 'left' | 'broken')[] = Array.from(
      { length: numEdges },
      (_, idx) => {
        if (rc >= count) return 'left';
        if (idx < rc - 1) return 'left';
        if (idx === rc - 1) return 'broken';
        return 'right';
      }
    );
    return {
      leftNullActive: true,
      rightNullActive: rc < count,
      edges,
      allFlipped: rc >= count,
    };
  }

  // Smart auto-detection for reverse linked list traces (e.g. Day 20)
  if (isReverseEpisode && count >= 2) {
    const badge = String(expressionBadge ?? '');
    const lowerBadge = badge.toLowerCase();
    const hasLeftArrowInBadge = badge.includes('←');
    const hasPrevPtr = pointers.find(
      (p) => p.label.toLowerCase() === 'prev' || p.id.toLowerCase() === 'p'
    );
    const hasHeadAtEnd = pointers.some(
      (p) =>
        p.index === count - 1 &&
        (p.label.toLowerCase().includes('head') || p.id.toLowerCase() === 'h')
    );

    if (
      sceneKind === 'summary' ||
      hasHeadAtEnd ||
      (sceneKind === 'optimal' &&
        (lowerBadge.includes('✓') || lowerBadge.includes('reversed')))
    ) {
      return {
        leftNullActive: true,
        rightNullActive: false,
        edges: Array.from({ length: numEdges }, () => 'left'),
        allFlipped: true,
      };
    }

    if (sceneKind === 'optimal' && (hasLeftArrowInBadge || hasPrevPtr)) {
      const prevIdx = hasPrevPtr ? Math.min(count - 1, Math.max(0, hasPrevPtr.index)) : 0;
      const rc = prevIdx + 1;
      const edges: ('right' | 'left' | 'broken')[] = Array.from(
        { length: numEdges },
        (_, idx) => {
          if (idx < rc - 1) return 'left';
          if (idx === rc - 1) return 'broken';
          return 'right';
        }
      );
      return {
        leftNullActive: true,
        rightNullActive: rc < count,
        edges,
        allFlipped: rc >= count,
      };
    }
  }

  return {
    leftNullActive: false,
    rightNullActive: true,
    edges: Array.from({ length: numEdges }, () => 'right'),
    allFlipped: false,
  };
}

export const LinkedListView: React.FC<LinkedListViewProps> = ({
  values,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'LINKED LIST',
  nullLabel,
  arrowDirections,
  reversedCount,
  isCycle = false,
  isReverseEpisode = false,
  sceneKind = 'optimal',
  list1,
  list2,
  isMerge = false,
  stepId = '',
  stepDurationInFrames = 120,
}) => {
  const { fps } = useVideoConfig();

  // Authentic 3-row Merge Mode (l1, l2, Merged with dummy node)
  if (isMerge && list1 && list1.length > 0 && list2 && list2.length > 0) {
    return (
      <MergeListPanel
        l1={list1}
        l2={list2}
        mergedValues={values}
        stepFrame={stepFrame}
        stepDurationInFrames={stepDurationInFrames}
        stepId={stepId}
        sceneKind={sceneKind}
        containerWidth={containerWidth}
        expressionBadge={expressionBadge}
        expressionTone={expressionTone}
        nullLabel={nullLabel ?? 'NULL'}
      />
    );
  }

  const count = values.length;

  const badgePop = spring({
    frame: stepFrame,
    fps,
    config: { damping: 22, stiffness: 320 },
  });

  // Smooth arrow-flip spring (~240ms) for curr.next = prev transitions
  const flipProgress = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 200 },
  });

  const linkState = resolveLinkDirections(
    count,
    arrowDirections,
    reversedCount,
    isReverseEpisode,
    sceneKind,
    expressionBadge,
    pointers
  );

  const effectiveNull =
    nullLabel ??
    (String(expressionBadge ?? '').includes('None') ? 'None' : 'NULL');

  // Responsive horizontal layout fitting nodes + arrows + NULL pill(s) inside containerWidth
  const showLeftNull = linkState.leftNullActive;
  const showRightNull = linkState.rightNullActive;
  const nullCount = (showLeftNull ? 1 : 0) + (showRightNull ? 1 : 0);
  const nullWidth = count >= 6 ? 78 : 88;
  const arrowWidth = count >= 6 ? 34 : showLeftNull && showRightNull ? 36 : 44;
  const nullArrowWidth = arrowWidth;

  const reservedForNulls =
    nullCount * nullWidth + nullCount * nullArrowWidth;
  const reservedForInnerArrows = Math.max(0, count - 1) * arrowWidth;
  const availForNodes = Math.max(
    count * 52,
    containerWidth - 20 - reservedForNulls - reservedForInnerArrows
  );
  const nodeSize = Math.min(96, Math.max(66, Math.floor(availForNodes / Math.max(1, count))));
  const nodeHeight = nodeSize;

  const totalRowWidth =
    count * nodeSize + reservedForInnerArrows + reservedForNulls;
  const rowStartX = (containerWidth - totalRowWidth) / 2;

  const getNodeCenterX = (index: number) => {
    const clamped = Math.max(0, Math.min(count - 1, index));
    const leftOffset = showLeftNull ? nullWidth + nullArrowWidth : 0;
    return rowStartX + leftOffset + clamped * (nodeSize + arrowWidth) + nodeSize / 2;
  };

  // Detect cycle target index for Day 21 Cycle Detection visual arc
  let cycleTargetIdx = -1;
  if (isCycle && count >= 3) {
    const lastVal = values[count - 1];
    for (let i = 0; i < count - 1; i++) {
      if (values[i] === lastVal) {
        cycleTargetIdx = i;
        break;
      }
    }
    if (cycleTargetIdx < 0) cycleTargetIdx = 1;
  }

  const topPointers = pointers.filter((p) => (p.position ?? 'top') === 'top');
  const bottomPointers = pointers.filter((p) => p.position === 'bottom');
  const getStackOffset = (list: PointerSpec[], idx: number) => {
    const target = list[idx].index;
    let c = 0;
    for (let i = 0; i < idx; i++) {
      if (list[i].index === target) c += 1;
    }
    return c;
  };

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
      {/* Header row (no array index labels!) */}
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
            gap: 14,
            fontFamily: "'Inter', sans-serif",
            fontSize: 17,
            color: COLORS.textMuted,
          }}
        >
          <LegendDot
            color={linkState.allFlipped || linkState.leftNullActive ? COLORS.green : COLORS.brandBlue}
            label={linkState.allFlipped ? 'Reversed (←)' : 'next pointer'}
          />
          {isCycle && <LegendDot color={COLORS.yellow} label="Cycle ↺" />}
        </div>
      </div>

      {/* Top pointer lane (prev, curr, nxt, slow, fast, head, tail) */}
      <div
        style={{
          position: 'relative',
          width: containerWidth,
          height: topPointers.length > 0 ? 74 : 16,
        }}
      >
        {topPointers.map((ptr, i) => (
          <NodePointerTag
            key={`${ptr.id}-${ptr.label}`}
            pointer={ptr}
            getCenterX={getNodeCenterX}
            stepFrame={stepFrame}
            stackOffset={getStackOffset(topPointers, i)}
            isBottom={false}
          />
        ))}
      </div>

      {/* Linked list chain: [NULL ←] (node) ⇄ (node) ... [→ NULL] */}
      <div
        style={{
          position: 'relative',
          width: containerWidth,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          height: nodeHeight + 10,
        }}
      >
        {/* Left NULL/None pill during reversal */}
        {showLeftNull && (
          <>
            <NullPill label={effectiveNull} width={nullWidth} accent={COLORS.green} />
            <ArrowConnector
              width={nullArrowWidth}
              direction="left"
              flipProgress={flipProgress}
            />
          </>
        )}

        {values.map((val, idx) => {
          const state: CellState = cellStates[String(idx)] ?? 'default';
          const palette = CELL_STYLE_MAP[state] ?? CELL_STYLE_MAP.default;
          const isLast = idx === count - 1;
          const edgeDir = !isLast ? linkState.edges[idx] : null;
          const stateBounce =
            state !== 'default' && state !== 'dim'
              ? spring({
                  frame: stepFrame,
                  fps,
                  config: { damping: 20, stiffness: 300 },
                })
              : 1;
          const activeScale =
            state === 'green'
              ? 1 + 0.05 * Math.sin(Math.min(1, stateBounce) * Math.PI * 0.5)
              : state === 'yellow' || state === 'blue' || state === 'purple' || state === 'orange'
                ? 1 + 0.04 * Math.min(1, stateBounce)
                : 1;

          return (
            <React.Fragment key={`ll-node-${idx}-${val}`}>
              {/* Linked-list node (circle/rounded pill — NO [0]/[1] index label!) */}
              <div
                style={{
                  width: nodeSize,
                  height: nodeHeight,
                  borderRadius: nodeSize >= 82 ? 26 : 22,
                  backgroundColor: palette.bg,
                  border: `3.5px solid ${palette.border}`,
                  boxShadow: palette.glow,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  position: 'relative',
                  transform: `scale(${activeScale})`,
                  flexShrink: 0,
                  boxSizing: 'border-box',
                }}
              >
                <span
                  style={{
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: nodeSize >= 86 ? 34 : 28,
                    fontWeight: 800,
                    color: palette.text,
                  }}
                >
                  {val}
                </span>
                {/* Subtle next-pointer node dot on the side */}
                <span
                  style={{
                    position: 'absolute',
                    right: 9,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    width: 6,
                    height: 6,
                    borderRadius: '50%',
                    backgroundColor: palette.border,
                    opacity: 0.75,
                  }}
                />
              </div>

              {edgeDir !== null && (
                <ArrowConnector
                  width={arrowWidth}
                  direction={edgeDir}
                  flipProgress={flipProgress}
                />
              )}
            </React.Fragment>
          );
        })}

        {/* Right NULL/None pill */}
        {showRightNull && (
          <>
            <ArrowConnector
              width={nullArrowWidth}
              direction="right"
              flipProgress={flipProgress}
            />
            <NullPill
              label={effectiveNull}
              width={nullWidth}
              accent={isCycle ? COLORS.textDim : COLORS.brandBlue}
              dimmed={isCycle}
            />
          </>
        )}
      </div>

      {/* Subtle cycle return arc for Day 21 Cycle Detection */}
      {isCycle && cycleTargetIdx >= 0 && count >= 3 && (
        <svg
          width={containerWidth}
          height={44}
          style={{ overflow: 'visible', pointerEvents: 'none', marginTop: 2 }}
        >
          <defs>
            <marker
              id="ll-cycle-arrow"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6.5"
              markerHeight="6.5"
              orient="auto"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill={COLORS.yellow} />
            </marker>
          </defs>
          <path
            d={`M ${getNodeCenterX(count - 1)} 4 C ${getNodeCenterX(count - 1)} 40, ${getNodeCenterX(cycleTargetIdx)} 40, ${getNodeCenterX(cycleTargetIdx)} 6`}
            fill="none"
            stroke={COLORS.yellow}
            strokeWidth={3}
            strokeDasharray="8 6"
            markerEnd="url(#ll-cycle-arrow)"
            opacity={0.85}
          />
          <g transform={`translate(${(getNodeCenterX(count - 1) + getNodeCenterX(cycleTargetIdx)) / 2}, 32)`}>
            <rect
              x={-52}
              y={-11}
              width={104}
              height={22}
              rx={11}
              fill="#07090F"
              stroke={COLORS.yellow}
              strokeWidth={1.4}
            />
            <text
              textAnchor="middle"
              dominantBaseline="central"
              fill={COLORS.yellow}
              fontSize={13}
              fontWeight={700}
              fontFamily="'JetBrains Mono', monospace"
            >
              cycle back
            </text>
          </g>
        </svg>
      )}

      {/* Bottom pointer lane */}
      {bottomPointers.length > 0 && (
        <div
          style={{
            position: 'relative',
            width: containerWidth,
            height: 76,
            marginTop: isCycle ? 6 : 8,
          }}
        >
          {bottomPointers.map((ptr, i) => (
            <NodePointerTag
              key={`${ptr.id}-${ptr.label}`}
              pointer={ptr}
              getCenterX={getNodeCenterX}
              stepFrame={stepFrame}
              stackOffset={getStackOffset(bottomPointers, i)}
              isBottom={true}
            />
          ))}
        </div>
      )}

      {/* Expression / state badge */}
      {expressionBadge && (
        <div
          style={{
            marginTop: 20,
            padding: '14px 28px',
            borderRadius: 16,
            backgroundColor: badgeStyle.bg,
            border: `2px solid ${badgeStyle.border}`,
            color: badgeStyle.text,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 28,
            fontWeight: 700,
            transform: `scale(${0.94 + 0.06 * badgePop})`,
            opacity: 1,
            boxShadow: '0 8px 28px rgba(0, 0, 0, 0.35)',
            textAlign: 'center',
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};

const NullPill: React.FC<{
  label: string;
  width: number;
  accent: string;
  dimmed?: boolean;
}> = ({ label, width, accent, dimmed = false }) => (
  <div
    style={{
      width,
      height: 48,
      borderRadius: 999,
      backgroundColor: dimmed ? 'rgba(15, 23, 42, 0.65)' : `${accent}1A`,
      border: `2px dashed ${accent}`,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontFamily: "'JetBrains Mono', monospace",
      fontSize: 18,
      fontWeight: 800,
      color: accent,
      letterSpacing: '0.06em',
      opacity: dimmed ? 0.6 : 1,
      flexShrink: 0,
      boxSizing: 'border-box',
    }}
  >
    {label}
  </div>
);

const ArrowConnector: React.FC<{
  width: number;
  direction: 'right' | 'left' | 'broken';
  flipProgress: number;
}> = ({ width, direction, flipProgress }) => {
  const isLeft = direction === 'left';
  const isBroken = direction === 'broken';
  const color = isLeft ? COLORS.green : isBroken ? COLORS.yellow : COLORS.brandBlue;
  // Smooth 180-degree rotation from right (0deg) to left (180deg) when curr.next = prev executes
  const angle = isLeft ? 180 * Math.min(1, flipProgress) : 0;

  return (
    <div
      style={{
        width,
        height: 28,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
      }}
    >
      {isBroken ? (
        <svg width={width} height={24} viewBox={`0 0 ${width} 24`}>
          <line
            x1={4}
            y1={12}
            x2={width - 4}
            y2={12}
            stroke={color}
            strokeWidth={3}
            strokeDasharray="4 4"
            opacity={0.75}
          />
          <text
            x={width / 2}
            y={17}
            textAnchor="middle"
            fill={color}
            fontSize={16}
            fontWeight={900}
            fontFamily="'JetBrains Mono', monospace"
          >
            ✕
          </text>
        </svg>
      ) : (
        <svg
          width={width}
          height={24}
          viewBox={`0 0 ${width} 24`}
          style={{
            transform: `rotate(${angle}deg)`,
            transformOrigin: '50% 50%',
          }}
        >
          <line
            x1={3}
            y1={12}
            x2={width - 10}
            y2={12}
            stroke={color}
            strokeWidth={4}
            strokeLinecap="round"
          />
          <path
            d={`M ${width - 13} 5 L ${width - 2} 12 L ${width - 13} 19 z`}
            fill={color}
          />
        </svg>
      )}
    </div>
  );
};

const NodePointerTag: React.FC<{
  pointer: PointerSpec;
  getCenterX: (idx: number) => number;
  stepFrame: number;
  stackOffset: number;
  isBottom: boolean;
}> = ({ pointer, getCenterX, stepFrame, stackOffset, isBottom }) => {
  const { fps } = useVideoConfig();
  const move = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 200 },
  });
  const startX = getCenterX(pointer.prevIndex ?? pointer.index);
  const endX = getCenterX(pointer.index);
  const x = startX + (endX - startX) * move;
  const color = pointer.color ?? COLORS.brandBlue;

  return (
    <div
      style={{
        position: 'absolute',
        left: x,
        top: isBottom ? stackOffset * 38 : undefined,
        bottom: isBottom ? undefined : stackOffset * 38,
        transform: 'translateX(-50%)',
        display: 'flex',
        flexDirection: isBottom ? 'column-reverse' : 'column',
        alignItems: 'center',
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          padding: '5px 12px',
          borderRadius: 999,
          backgroundColor: `${color}24`,
          border: `2px solid ${color}`,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 18,
          fontWeight: 800,
          color,
          whiteSpace: 'nowrap',
          boxShadow: `0 0 14px ${color}40`,
        }}
      >
        {pointer.label}
      </div>
      <div
        style={{
          width: 0,
          height: 0,
          borderLeft: '7px solid transparent',
          borderRight: '7px solid transparent',
          borderTop: isBottom ? undefined : `9px solid ${color}`,
          borderBottom: isBottom ? `9px solid ${color}` : undefined,
        }}
      />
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

const MergeListPanel: React.FC<{
  l1: (number | string)[];
  l2: (number | string)[];
  mergedValues: (number | string)[];
  stepFrame: number;
  stepDurationInFrames: number;
  stepId: string;
  sceneKind: string;
  containerWidth: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  nullLabel: string;
}> = ({
  l1,
  l2,
  mergedValues,
  stepFrame,
  stepDurationInFrames,
  stepId,
  sceneKind,
  containerWidth,
  expressionBadge,
  expressionTone = 'neutral',
  nullLabel,
}) => {
  const sid = stepId.toLowerCase();
  const isFinal =
    sceneKind === 'summary' ||
    sid.includes('trace2') ||
    sid.includes('trace_2') ||
    sid.includes('done');
  const isTrace1 = !isFinal && sceneKind === 'optimal';

  const isSubStep2 = isTrace1 && stepFrame >= Math.max(15, Math.floor(stepDurationInFrames * 0.48));

  // Determine exact consumed counts, active head pointers, comparison state, and attached merged chain
  let l1Consumed = 0;
  let l2Consumed = 0;
  let l1Ptr = 0;
  let l2Ptr = 0;
  let attached: (number | string)[] = [];
  let dynamicBadge = expressionBadge ?? 'Compare heads & attach smaller';
  let dynamicTone = expressionTone;

  if (sceneKind === 'hook' || sceneKind === 'brute_force') {
    l1Consumed = 0;
    l2Consumed = 0;
    l1Ptr = 0;
    l2Ptr = 0;
    attached = [];
    dynamicBadge = sceneKind === 'hook' ? 'Two separate sorted lists → merge with dummy' : expressionBadge ?? 'Avoid head edge-case bugs';
  } else if (isFinal) {
    l1Consumed = l1.length;
    l2Consumed = l2.length;
    l1Ptr = -1;
    l2Ptr = -1;
    attached = mergedValues.length > 0 ? mergedValues : [...l1, ...l2];
    dynamicBadge = 'return dummy.next ✓';
    dynamicTone = 'green';
  } else if (isSubStep2) {
    // Sub-step 2: 1 already attached; now compare 3 vs 2 -> attach 2!
    l1Consumed = 1;
    l2Consumed = 0;
    l1Ptr = 1;
    l2Ptr = 0;
    attached = [l1[0], l2[0]];
    dynamicBadge = `${l1[1]} vs ${l2[0]} → attach ${l2[0]} (l2 advances)`;
    dynamicTone = 'yellow';
  } else {
    // Sub-step 1: compare 1 vs 2 -> attach 1!
    l1Consumed = 0;
    l2Consumed = 0;
    l1Ptr = 0;
    l2Ptr = 0;
    attached = [l1[0]];
    dynamicBadge = `${l1[0]} vs ${l2[0]} → attach ${l1[0]} (l1 advances)`;
    dynamicTone = 'yellow';
  }

  const badgeStyle = TONE_COLORS[dynamicTone] ?? TONE_COLORS.neutral;
  const labelW = 104;
  const nodeSz = 56;
  const arrowW = 24;
  const nullW = 62;

  const renderInputRow = (
    rowName: string,
    items: (number | string)[],
    consumedCount: number,
    activeIdx: number,
    accent: string,
    isWinnerHead: boolean
  ) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 14, width: '100%' }}>
      <div
        style={{
          width: labelW,
          flexShrink: 0,
          padding: '8px 10px',
          borderRadius: 12,
          backgroundColor: `${accent}20`,
          border: `2px solid ${accent}`,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 18,
          fontWeight: 800,
          color: accent,
          textAlign: 'center',
          boxSizing: 'border-box',
        }}
      >
        {rowName}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'nowrap' }}>
        {items.map((val, idx) => {
          const isConsumed = idx < consumedCount;
          const isHead = idx === activeIdx;
          const isComparing = sceneKind === 'optimal' && !isFinal && isHead;
          const border = isConsumed
            ? 'rgba(71, 85, 105, 0.5)'
            : isWinnerHead && isHead
              ? COLORS.green
              : isComparing
                ? COLORS.yellow
                : accent;
          const bg = isConsumed
            ? 'rgba(15, 23, 42, 0.45)'
            : isWinnerHead && isHead
              ? COLORS.greenBg
              : isComparing
                ? COLORS.yellowBg
                : `${accent}1A`;
          const textCol = isConsumed
            ? '#64748B'
            : isWinnerHead && isHead
              ? '#A7F3D0'
              : isComparing
                ? '#FEF08A'
                : '#F8FAFC';

          return (
            <React.Fragment key={`${rowName}-${idx}-${val}`}>
              <div style={{ position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                {isHead && (
                  <span
                    style={{
                      position: 'absolute',
                      top: -24,
                      padding: '1px 8px',
                      borderRadius: 999,
                      backgroundColor: isWinnerHead ? COLORS.green : accent,
                      color: '#07090F',
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 11,
                      fontWeight: 900,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {rowName === 'l1' ? 'p1' : 'p2'}
                  </span>
                )}
                <div
                  style={{
                    width: nodeSz,
                    height: nodeSz,
                    borderRadius: 16,
                    backgroundColor: bg,
                    border: `3px solid ${border}`,
                    boxShadow: isComparing ? `0 0 18px ${isWinnerHead ? COLORS.green : COLORS.yellow}66` : 'none',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 24,
                    fontWeight: 800,
                    color: textCol,
                    opacity: isConsumed ? 0.35 : 1,
                    textDecoration: isConsumed ? 'line-through' : 'none',
                    boxSizing: 'border-box',
                  }}
                >
                  {val}
                </div>
              </div>
              <TinyArrow width={arrowW} color={isConsumed ? '#475569' : accent} opacity={isConsumed ? 0.35 : 0.9} />
            </React.Fragment>
          );
        })}
        <NullPill label={nullLabel} width={nullW} accent={consumedCount >= items.length ? COLORS.green : '#64748B'} dimmed={consumedCount < items.length} />
      </div>
    </div>
  );

  // Compact node size for row 3 so dummy + 6 nodes + NULL fit inside containerWidth cleanly
  const mNodeSz = attached.length >= 5 ? 50 : 56;
  const mArrowW = attached.length >= 5 ? 18 : 24;
  const l1Wins = sceneKind === 'optimal' && !isFinal && !isSubStep2;
  const l2Wins = sceneKind === 'optimal' && !isFinal && isSubStep2;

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
          MERGE TWO SORTED LISTS
        </span>
        <span
          style={{
            padding: '4px 12px',
            borderRadius: 999,
            backgroundColor: isFinal ? COLORS.greenBg : 'rgba(129, 140, 248, 0.16)',
            border: `1.5px solid ${isFinal ? COLORS.green : COLORS.brandIndigo}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 15,
            fontWeight: 800,
            color: isFinal ? '#A7F3D0' : '#C7D2FE',
          }}
        >
          {isFinal ? 'MERGED ✓' : sceneKind === 'hook' ? '2 INPUT LISTS' : 'DUMMY HEAD'}
        </span>
      </div>

      {/* 3-row merge card */}
      <div
        style={{
          width: containerWidth,
          padding: '32px 22px 24px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.82)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          gap: 32,
          boxSizing: 'border-box',
        }}
      >
        {renderInputRow('l1', l1, l1Consumed, l1Ptr, '#38BDF8', l1Wins)}
        {renderInputRow('l2', l2, l2Consumed, l2Ptr, '#C084FC', l2Wins)}

        {/* Row 3: Merged result starting with dummy node */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 14,
            width: '100%',
            paddingTop: 18,
            borderTop: '1.5px dashed rgba(148, 163, 184, 0.32)',
          }}
        >
          <div
            style={{
              width: labelW,
              flexShrink: 0,
              padding: '8px 10px',
              borderRadius: 12,
              backgroundColor: COLORS.greenBg,
              border: `2px solid ${COLORS.green}`,
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 17,
              fontWeight: 800,
              color: '#A7F3D0',
              textAlign: 'center',
              boxSizing: 'border-box',
            }}
          >
            Merged
          </div>

          <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'nowrap' }}>
            {/* Dummy head node */}
            <div style={{ position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
              <span
                style={{
                  position: 'absolute',
                  top: -22,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 11,
                  fontWeight: 800,
                  color: '#A5B4FC',
                  whiteSpace: 'nowrap',
                }}
              >
                dummy
              </span>
              <div
                style={{
                  width: mNodeSz + 10,
                  height: mNodeSz,
                  borderRadius: 14,
                  backgroundColor: 'rgba(129, 140, 248, 0.16)',
                  border: `2.5px dashed ${COLORS.brandIndigo}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 20,
                  fontWeight: 800,
                  color: '#C7D2FE',
                  boxSizing: 'border-box',
                }}
              >
                0
              </div>
            </div>

            {attached.length === 0 ? (
              <>
                <TinyArrow width={mArrowW} color={COLORS.brandIndigo} opacity={0.65} />
                <div
                  style={{
                    padding: '8px 18px',
                    borderRadius: 12,
                    border: '2px dashed rgba(148, 163, 184, 0.4)',
                    fontFamily: "'JetBrains Mono', monospace",
                    fontSize: 16,
                    fontWeight: 700,
                    color: '#94A3B8',
                  }}
                >
                  tail = dummy (ready)
                </div>
              </>
            ) : (
              <>
                {attached.map((val, idx) => {
                  const isTail = idx === attached.length - 1;
                  return (
                    <React.Fragment key={`m-${idx}-${val}`}>
                      <TinyArrow width={mArrowW} color={COLORS.green} opacity={0.95} />
                      <div style={{ position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                        {isTail && (
                          <span
                            style={{
                              position: 'absolute',
                              top: -22,
                              padding: '1px 7px',
                              borderRadius: 999,
                              backgroundColor: COLORS.green,
                              color: '#07090F',
                              fontFamily: "'JetBrains Mono', monospace",
                              fontSize: 11,
                              fontWeight: 900,
                              whiteSpace: 'nowrap',
                            }}
                          >
                            tail
                          </span>
                        )}
                        <div
                          style={{
                            width: mNodeSz,
                            height: mNodeSz,
                            borderRadius: 14,
                            backgroundColor: COLORS.greenBg,
                            border: `3px solid ${COLORS.green}`,
                            boxShadow: isFinal || isTail ? '0 0 18px rgba(52, 211, 153, 0.35)' : 'none',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontFamily: "'JetBrains Mono', monospace",
                            fontSize: mNodeSz >= 54 ? 23 : 21,
                            fontWeight: 800,
                            color: '#A7F3D0',
                            boxSizing: 'border-box',
                          }}
                        >
                          {val}
                        </div>
                      </div>
                    </React.Fragment>
                  );
                })}
                {isFinal && (
                  <>
                    <TinyArrow width={mArrowW} color={COLORS.green} opacity={0.9} />
                    <NullPill label={nullLabel} width={58} accent={COLORS.green} />
                  </>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Expression badge */}
      {dynamicBadge && (
        <div
          style={{
            marginTop: 18,
            padding: '12px 26px',
            borderRadius: 16,
            backgroundColor: badgeStyle.bg,
            border: `2px solid ${badgeStyle.border}`,
            color: badgeStyle.text,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 25,
            fontWeight: 700,
            opacity: 1,
            textAlign: 'center',
            boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
          }}
        >
          {dynamicBadge}
        </div>
      )}
    </div>
  );
};

const TinyArrow: React.FC<{ width: number; color: string; opacity?: number }> = ({
  width,
  color,
  opacity = 1,
}) => (
  <svg width={width} height={20} viewBox={`0 0 ${width} 20`} style={{ flexShrink: 0, opacity }}>
    <line x1={2} y1={10} x2={width - 7} y2={10} stroke={color} strokeWidth={3} strokeLinecap="round" />
    <path d={`M ${width - 9} 4 L ${width - 1} 10 L ${width - 9} 16 z`} fill={color} />
  </svg>
);
