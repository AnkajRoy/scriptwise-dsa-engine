import React from 'react';
import { SAFE_ZONE } from '../constants';
import type { TimelineData, TimelineStep, VisualType } from '../types';
import { ArrayStrip } from './ArrayStrip';
import { BarChartView } from './BarChartView';
import { BucketView } from './BucketView';
import { DpArrayView } from './DpArrayView';
import { DualArrayView } from './DualArrayView';
import { GridGraphView } from './GridGraphView';
import { HeapView } from './HeapView';
import { IntervalsView } from './IntervalsView';
import { LinkedListView, isLinkedListEpisode } from './LinkedListView';
import { TreeView } from './TreeView';

const VALID_VISUAL_TYPES = new Set<VisualType>([
  'array',
  'stack',
  'linked_list',
  'tree',
  'grid_graph',
  'heap',
  'dp_array',
  'intervals',
  'bars',
  'buckets',
]);

function parseNumberList(raw: string): number[] {
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter((s) => /^-?\d+$/.test(s))
    .map(Number);
}

function extractMergeLists(
  episode: TimelineData['episode'],
  step: TimelineStep,
  fallbackValues: (number | string)[]
): { list1: (number | string)[]; list2: (number | string)[] } | null {
  if (step.list1?.length && step.list2?.length) {
    return { list1: step.list1, list2: step.list2 };
  }
  if (episode.list1?.length && episode.list2?.length) {
    return { list1: episode.list1, list2: episode.list2 };
  }
  // Try parsing from narration/description (e.g. "1, 3, 5 aur 2, 4, 6")
  const text = `${episode.description ?? ''} ${step.narration ?? ''} ${step.caption ?? ''}`;
  const bracketPair = text.match(
    /l1\s*=\s*\[([^\]]+)\][^[]*l2\s*=\s*\[([^\]]+)\]/i
  );
  if (bracketPair) {
    const a = parseNumberList(bracketPair[1]);
    const b = parseNumberList(bracketPair[2]);
    if (a.length && b.length) return { list1: a, list2: b };
  }
  const hinglishPair = text.match(
    /(\d+\s*,\s*\d+(?:\s*,\s*\d+)*)\s+(?:aur|and)\s+(\d+\s*,\s*\d+(?:\s*,\s*\d+)*)/i
  );
  if (hinglishPair) {
    const a = parseNumberList(hinglishPair[1]);
    const b = parseNumberList(hinglishPair[2]);
    if (a.length && b.length) return { list1: a, list2: b };
  }
  // Fallback: split sorted array into alternating sorted halves ([1,2,3,4,5,6] -> [1,3,5], [2,4,6])
  if (fallbackValues.length >= 2) {
    const l1 = fallbackValues.filter((_, i) => i % 2 === 0);
    const l2 = fallbackValues.filter((_, i) => i % 2 === 1);
    if (l1.length && l2.length) return { list1: l1, list2: l2 };
  }
  return null;
}

function extractPairedArrayRows(
  episode: TimelineData['episode'],
  step: TimelineStep,
  values: (number | string)[]
): { label: string; values: (number | string)[]; tone?: 'cyan' | 'amber' | 'green' | 'red' | 'default' }[] | null {
  if (step.pairedArrays && step.pairedArrays.length >= 2) return step.pairedArrays;
  if (episode.pairedArrays && episode.pairedArrays.length >= 2) return episode.pairedArrays;

  let gas = step.gas ?? episode.gas;
  let cost = step.cost ?? episode.cost;
  let diff = step.diff ?? episode.diff;

  const text = `${episode.description ?? ''} ${step.narration ?? ''} ${step.caption ?? ''}`;
  if (!gas || !cost) {
    const gBracket = text.match(/gas\s*=\s*\[([^\]]+)\]/i);
    const cBracket = text.match(/cost\s*=\s*\[([^\]]+)\]/i);
    if (gBracket && cBracket) {
      gas = parseNumberList(gBracket[1]);
      cost = parseNumberList(cBracket[1]);
    }
  }
  if (!gas || !cost) {
    const gSpoken = text.match(/gas\s+(?:equals|=)\s*(-?\d+(?:\s*,\s*-?\d+)+)/i);
    const cSpoken = text.match(/cost\s+(?:equals|=)\s*(-?\d+(?:\s*,\s*-?\d+)+)/i);
    if (gSpoken && cSpoken) {
      gas = parseNumberList(gSpoken[1]);
      cost = parseNumberList(cSpoken[1]);
    }
  }

  if (gas && cost && gas.length > 0 && gas.length === cost.length) {
    if (!diff || diff.length !== gas.length) {
      diff = gas.map((g, i) => Number(g) - Number(cost![i]));
    }
    return [
      { label: 'gas', values: gas, tone: 'cyan' },
      { label: 'cost', values: cost, tone: 'amber' },
      { label: 'diff (g−c)', values: diff, tone: 'default' },
    ];
  }

  // Known Gas Station fallback check: if id mentions gas_station and array is [-2,-2,-2,3,3]
  const hay = `${episode.id} ${episode.title}`.toLowerCase();
  if (
    hay.includes('gas_station') ||
    hay.includes('gas station')
  ) {
    const numArr = values.map(Number);
    if (numArr.length === 5 && numArr.every((v) => !Number.isNaN(v))) {
      // Derive display gas/cost when exact canonical example [-2,-2,-2,3,3] is present
      if (numArr.join(',') === '-2,-2,-2,3,3') {
        return [
          { label: 'gas', values: [1, 2, 3, 4, 5], tone: 'cyan' },
          { label: 'cost', values: [3, 4, 5, 1, 2], tone: 'amber' },
          { label: 'diff (g−c)', values: [-2, -2, -2, 3, 3], tone: 'default' },
        ];
      }
    }
  }
  return null;
}

export function resolveVisualType(
  episode: Pick<TimelineData['episode'], 'id' | 'title' | 'subtitle' | 'visualType'>,
  step?: Pick<
    TimelineStep,
    | 'visualType'
    | 'treeNodes'
    | 'grid'
    | 'heapItems'
    | 'dpValues'
    | 'dpArrows'
    | 'intervals'
    | 'waterLevels'
    | 'buckets'
    | 'stackItems'
    | 'stackValues'
    | 'stackAction'
  >
): VisualType {
  // 1. Explicit override on step or episode
  const stepVt = String(step?.visualType ?? '').trim().toLowerCase() as VisualType;
  if (VALID_VISUAL_TYPES.has(stepVt)) return stepVt;

  const epVt = String(episode.visualType ?? '').trim().toLowerCase() as VisualType;
  if (VALID_VISUAL_TYPES.has(epVt)) return epVt;

  // 2. Explicit structured data override on step
  if (step?.grid && step.grid.length > 0) return 'grid_graph';
  if (step?.treeNodes && step.treeNodes.length > 0) return 'tree';
  if (step?.heapItems && step.heapItems.length > 0) return 'heap';
  if (step?.intervals && step.intervals.length > 0) return 'intervals';
  if (step?.waterLevels && step.waterLevels.length > 0) return 'bars';
  if (step?.buckets && step.buckets.length > 0) return 'buckets';
  if ((step?.dpValues && step.dpValues.length > 0) || (step?.dpArrows && step.dpArrows.length > 0)) {
    return 'dp_array';
  }

  const hay = `${episode.id} ${episode.title} ${episode.subtitle}`.toLowerCase();

  // 3. Topic auto-detection (order matters: grid/island BEFORE tree's dfs/bfs)
  if (isLinkedListEpisode(episode, step)) return 'linked_list';

  if (
    hay.includes('island') ||
    hay.includes('number_of_islands') ||
    hay.includes('flood_fill') ||
    hay.includes('flood fill') ||
    hay.includes('grid_graph') ||
    /\b2d\s+grid\b/.test(hay) ||
    /\bmatrix\b/.test(hay)
  ) {
    return 'grid_graph';
  }

  if (
    hay.includes('heap') ||
    hay.includes('kth_largest') ||
    hay.includes('kth largest') ||
    hay.includes('priority_queue') ||
    hay.includes('priority queue')
  ) {
    return 'heap';
  }

  if (hay.includes('interval')) {
    return 'intervals';
  }

  if (
    hay.includes('rain_water') ||
    hay.includes('rain water') ||
    hay.includes('trapping_rain') ||
    hay.includes('trapping rain') ||
    hay.includes('histogram') ||
    hay.includes('elevation')
  ) {
    return 'bars';
  }

  if (
    hay.includes('bucket') ||
    hay.includes('top_k_frequent') ||
    hay.includes('top k frequent')
  ) {
    return 'buckets';
  }

  if (
    hay.includes('tree') ||
    hay.includes('bst') ||
    hay.includes('max_depth') ||
    hay.includes('max depth') ||
    hay.includes('level_order') ||
    hay.includes('level order')
  ) {
    return 'tree';
  }

  if (
    !hay.includes('kadane') &&
    (hay.includes('climbing_stairs') ||
      hay.includes('climbing stairs') ||
      hay.includes('house_robber') ||
      hay.includes('house robber') ||
      hay.includes('coin_change') ||
      hay.includes('coin change') ||
      hay.includes('increasing_subsequence') ||
      hay.includes('increasing subsequence') ||
      /\blis\b/.test(hay) ||
      /\b1d\s+dp\b/.test(hay) ||
      /\bdp\b/.test(hay))
  ) {
    return 'dp_array';
  }

  if (
    Array.isArray(step?.stackItems) ||
    Array.isArray(step?.stackValues) ||
    (step?.stackAction && step.stackAction !== 'idle')
  ) {
    return 'stack';
  }

  return 'array';
}

export function getDefaultVisualLabel(
  visualType: VisualType,
  values: (number | string)[],
  isSummary: boolean
): string {
  switch (visualType) {
    case 'linked_list':
      return 'LINKED LIST';
    case 'tree':
      return 'BINARY TREE';
    case 'grid_graph':
      return '2D GRID GRAPH';
    case 'heap':
      return 'MIN-HEAP';
    case 'dp_array':
      return 'DP TABLE';
    case 'intervals':
      return 'INTERVAL TIMELINE';
    case 'bars':
      return 'ELEVATION BARS';
    case 'buckets':
      return 'FREQ BUCKETS';
    default: {
      if (isSummary) return 'RESULT';
      const hasStrings = values.some((v) => typeof v === 'string');
      return hasStrings ? 'INPUT STRING' : 'INPUT ARRAY';
    }
  }
}

export interface VisualStageProps {
  visualType: VisualType;
  episode: TimelineData['episode'];
  step: TimelineStep;
  values: (number | string)[];
  stepFrame: number;
  title: string;
  containerWidth?: number;
}

export const VisualStage: React.FC<VisualStageProps> = ({
  visualType,
  episode,
  step,
  values,
  stepFrame,
  title,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
}) => {
  const epHaystack = `${episode.id} ${episode.title} ${episode.subtitle}`.toLowerCase();

  switch (visualType) {
    case 'linked_list': {
      const isCycle = epHaystack.includes('cycle') || epHaystack.includes('loop');
      const isReverse = epHaystack.includes('reverse');
      const isMerge =
        epHaystack.includes('merge') ||
        Boolean(step.list1?.length && step.list2?.length) ||
        Boolean(episode.list1?.length && episode.list2?.length);
      const mergeLists = isMerge ? extractMergeLists(episode, step, values) : null;
      return (
        <LinkedListView
          values={values}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          nullLabel={step.nullLabel ?? episode.nullLabel}
          arrowDirections={step.arrowDirections}
          reversedCount={step.reversedCount}
          isCycle={isCycle}
          isReverseEpisode={isReverse}
          isMerge={isMerge}
          list1={mergeLists?.list1}
          list2={mergeLists?.list2}
          stepId={step.id}
          stepDurationInFrames={step.durationInFrames}
          sceneKind={step.scene}
        />
      );
    }

    case 'tree':
      return (
        <TreeView
          values={values}
          treeNodes={step.treeNodes}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          episodeId={episode.id}
          episodeSubtitle={episode.subtitle}
          sceneKind={step.scene}
        />
      );

    case 'grid_graph':
      return (
        <GridGraphView
          values={values}
          grid={step.grid}
          gridVisited={step.gridVisited}
          islandsCount={step.islandsCount}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          target={episode.target}
        />
      );

    case 'heap':
      return (
        <HeapView
          values={values}
          heapItems={step.heapItems}
          cellStates={step.cellStates}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          sceneKind={step.scene}
        />
      );

    case 'dp_array':
      return (
        <DpArrayView
          values={values}
          dpValues={step.dpValues}
          dpArrows={step.dpArrows}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          episodeId={episode.id}
          episodeSubtitle={episode.subtitle}
          sceneKind={step.scene}
        />
      );

    case 'intervals':
      return (
        <IntervalsView
          values={values}
          intervals={step.intervals}
          cellStates={step.cellStates}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          sceneKind={step.scene}
        />
      );

    case 'bars':
      return (
        <BarChartView
          values={values}
          waterLevels={step.waterLevels}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          sceneKind={step.scene}
        />
      );

    case 'buckets':
      return (
        <BucketView
          values={values}
          buckets={step.buckets}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
          target={episode.target}
          sceneKind={step.scene}
        />
      );

    case 'stack':
    case 'array':
    default: {
      const pairedRows =
        visualType === 'array'
          ? extractPairedArrayRows(episode, step, values)
          : null;
      if (pairedRows) {
        return (
          <DualArrayView
            rows={pairedRows}
            cellStates={step.cellStates}
            pointers={step.pointers}
            stepFrame={stepFrame}
            containerWidth={containerWidth}
            expressionBadge={step.expressionBadge}
            expressionTone={step.expressionTone}
            title={episode.arrayLabel || 'GAS / COST / DIFF'}
            sceneKind={step.scene}
          />
        );
      }
      return (
        <ArrayStrip
          values={values}
          cellStates={step.cellStates}
          pointers={step.pointers}
          stepFrame={stepFrame}
          containerWidth={containerWidth}
          expressionBadge={step.expressionBadge}
          expressionTone={step.expressionTone}
          title={title}
        />
      );
    }
  }
};
