export type CellState = 'default' | 'yellow' | 'red' | 'green' | 'blue' | 'purple' | 'orange' | 'dim';

export type PointerName = 'L' | 'R' | 'slow' | 'fast' | (string & {});

export type PointerPosition = 'top' | 'bottom';

export type SceneKind =
  | 'hook'
  | 'question'
  | 'concept'
  | 'brute_force'
  | 'complexity_race'
  | 'optimal'
  | 'summary'
  | 'outro';

export interface PointerSpec {
  id: PointerName;
  label: string;
  index: number;
  prevIndex?: number;
  color?: string;
  position?: PointerPosition;
}

export interface ComplexityBar {
  label: string;
  notation?: string;
  operations?: number;
  displayOps?: string;
  ratio?: number; // 0..1 visual max length
  color?: string;
  badge?: string;
  // Alternate fields sent by day11–day30 episode JSONs
  value?: string;
  detail?: string;
  pct?: number; // 0..100 visual max length
  tone?: 'red' | 'yellow' | 'green' | (string & {});
}

export interface ComplexityConfig {
  title: string;
  subtitle?: string;
  nLabel?: string;
  bars: ComplexityBar[];
}

export interface CodeConfig {
  filename: string;
  language: 'python';
  lines: string[];
}

export interface DmRecipient {
  name: string;
  initials: string;
  handle?: string;
  selected?: boolean;
  accentColor: string;
}

export type VisualType =
  | 'array'
  | 'stack'
  | 'linked_list'
  | 'tree'
  | 'grid_graph'
  | 'heap'
  | 'dp_array'
  | 'intervals'
  | 'bars'
  | 'buckets';

export interface TreeNodeSpec {
  id: number;
  value: number | string;
  left?: number | null;
  right?: number | null;
  rangeLabel?: string; // e.g. "(-∞, 5)" for Validate BST
  state?: CellState;
}

export interface IntervalSpec {
  start: number;
  end: number;
  label?: string;
  state?: CellState;
}

export interface DpArrowSpec {
  from: number;
  to: number;
  label?: string;
  color?: string;
}

export interface BucketSpec {
  freq: number;
  items: (number | string)[];
  active?: boolean;
}

export interface PairedArrayRow {
  label: string;
  values: (number | string)[];
  tone?: 'cyan' | 'amber' | 'green' | 'red' | 'default';
}

export interface TimelineStep {
  id: string;
  scene: SceneKind;
  phaseLabel: string;
  title: string;
  caption: string;
  narration: string;
  weight: number;
  startSec: number;
  endSec: number;
  startFrame: number;
  endFrame: number;
  durationInFrames: number;
  sfx?: 'none' | 'pop' | 'whoosh' | 'match';
  // Visual payloads
  array?: (number | string)[];
  arrayValues?: (number | string)[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  activeLines?: number[]; // 1-based line numbers
  complexity?: ComplexityConfig;
  bullets?: string[];
  // Optional Stack visualization fields
  stackItems?: (number | string)[];
  stackValues?: (number | string)[];
  stackAction?: 'push' | 'pop' | 'idle' | (string & {});
  stackActionItem?: number | string;
  stackLabel?: string;
  // Optional Concept-Intro card fields
  conceptText?: string;
  conceptSubtitle?: string;
  // Optional Linked List visualization fields
  visualType?: VisualType | (string & {});
  arrowDirections?: ('right' | 'left' | 'none')[];
  reversedCount?: number;
  nullLabel?: string;
  // Optional Multi-Input fields (Merge Two Sorted Lists, Gas Station, etc.)
  list1?: (number | string)[];
  list2?: (number | string)[];
  gas?: number[];
  cost?: number[];
  diff?: number[];
  pairedArrays?: PairedArrayRow[];
  // Optional Adaptive VisualStage override fields (future episodes)
  treeNodes?: TreeNodeSpec[];
  grid?: (number | string)[][];
  gridVisited?: string[]; // "r,c" keys
  islandsCount?: number;
  heapItems?: (number | string)[];
  dpValues?: (number | string)[];
  dpArrows?: DpArrowSpec[];
  intervals?: IntervalSpec[];
  waterLevels?: number[];
  buckets?: BucketSpec[];
  // Optional alignment diagnostics
  splitConfidence?: string;
}

export interface SfxEvent {
  type: 'pop' | 'whoosh' | 'match';
  timeSec: number;
  frame: number;
  stepId: string;
}

export interface TimelineAudio {
  voFile: string | null;
  sfxFile: string | null;
  sampleRate: number;
  sfxStartAfterSec: number;
  mode: 'gemini-tts' | 'dry-run' | 'none';
  alignmentMethod?: string;
  totalDriftSec?: number;
}

export interface TimelineData {
  version: string;
  fps: number;
  width: number;
  height: number;
  durationSec: number;
  durationInFrames: number;
  episode: {
    id: string;
    dayLabel: string;
    series: string;
    handle: string;
    title: string;
    subtitle: string;
    target?: number | string;
    targetLabel?: string;
    arrayLabel?: string;
    visualType?: VisualType | (string & {});
    nullLabel?: string;
    array: (number | string)[];
    list1?: (number | string)[];
    list2?: (number | string)[];
    gas?: number[];
    cost?: number[];
    diff?: number[];
    pairedArrays?: PairedArrayRow[];
    description?: string;
    code: CodeConfig;
    outroRecipients: DmRecipient[];
  };
  audio: TimelineAudio;
  pausesSec: number[];
  sfxEvents: SfxEvent[];
  steps: TimelineStep[];
}
