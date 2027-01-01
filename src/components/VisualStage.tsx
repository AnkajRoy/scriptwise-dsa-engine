import React from 'react';
import { SAFE_ZONE } from '../constants';
import type { TimelineData, TimelineStep, VisualType } from '../types';
import { ArrayStrip } from './ArrayStrip';
import { BarChartView } from './BarChartView';
import { BucketView } from './BucketView';
import { DpArrayView } from './DpArrayView';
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
    default:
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
};
