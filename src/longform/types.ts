import type {
  CellState,
  CodeConfig,
  ComplexityConfig,
  PointerSpec,
} from '../types';

export type LongformStepKind =
  | 'title_card'
  | 'visual'
  | 'complexity'
  | 'summary'
  | 'outro';

export interface DpDependencyArrow {
  /** Source cell [row, col] being looked up (e.g. up, left, diagonal) */
  from: [number, number];
  /** Target cell [row, col] being computed */
  to: [number, number];
  /** Optional short label rendered near arrow midpoint (e.g. "diag +1", "up", "left") */
  label?: string;
  color?: string;
}

export interface DpGridSpec {
  title?: string;
  rowLabels?: string[];
  colLabels?: string[];
  values: (number | string)[][];
  /** Currently active cell [row, col] */
  activeCell?: [number, number];
  /** Keys formatted as "row,col" (0-based) */
  cellStates?: Record<string, CellState>;
  /** Dependency arrows for up / left / diagonal lookups */
  arrows?: DpDependencyArrow[];
  /** Optional recurrence formula shown below the grid */
  formula?: string;
}

export interface LongformStep {
  id: string;
  kind: LongformStepKind;
  phaseLabel: string;
  title: string;
  subtitle?: string;
  caption: string;
  narration: string;
  weight?: number;
  startSec: number;
  endSec: number;
  startFrame: number;
  endFrame: number;
  durationInFrames: number;
  sfx?: 'none' | 'pop' | 'whoosh' | 'match';
  // Left panel (code)
  code?: CodeConfig;
  activeLines?: number[];
  // Right panel (1D array/dp[] strip and/or 2D DP grid and/or complexity race)
  arrayTitle?: string;
  array?: (number | string)[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'blue' | 'yellow' | 'red' | 'green';
  dpGrid?: DpGridSpec;
  complexity?: ComplexityConfig;
  bullets?: string[];
}

export interface LongformChapterTimeline {
  version: string;
  fps: number;
  width: number;
  height: number;
  durationSec: number;
  durationInFrames: number;
  episode: {
    id: string;
    series: string;
    handle: string;
    title: string;
    subtitle?: string;
  };
  chapter: {
    index: number;
    total: number;
    id: string;
    label: string;
    title: string;
    subtitle?: string;
    code: CodeConfig;
  };
  audio: {
    voFile: string | null;
    sfxFile: string | null;
    sampleRate: number;
    voice: string;
    language: string;
    atempo: number;
    mode: 'gemini-tts' | 'dry-run' | 'none';
  };
  pausesSec: number[];
  steps: LongformStep[];
}
