import type { CellState, DmRecipient } from './types';

export const VIDEO_WIDTH = 1080;
export const VIDEO_HEIGHT = 1920;
export const VIDEO_FPS = 30;

/**
 * Mobile UI safe zone for YouTube Shorts and Instagram Reels.
 * All critical text, visuals, captions, and CTAs MUST render inside this box.
 */
export const SAFE_ZONE = {
  TOP: 160,
  BOTTOM: 220,
  LEFT: 64,
  RIGHT: 64,
  CONTENT_WIDTH: VIDEO_WIDTH - 64 - 64, // 952px
  CONTENT_HEIGHT: VIDEO_HEIGHT - 160 - 220, // 1540px
} as const;

export const COLORS = {
  bg: '#07090F',
  bgAlt: '#0C1220',
  surface: '#111827',
  surfaceElevated: '#161F33',
  terminalBg: '#0D1117',
  terminalHeader: '#161B22',
  border: 'rgba(148, 163, 184, 0.18)',
  borderStrong: 'rgba(148, 163, 184, 0.32)',
  text: '#F8FAFC',
  textMuted: '#94A3B8',
  textDim: '#64748B',
  brandBlue: '#38BDF8',
  brandIndigo: '#818CF8',
  yellow: '#FACC15',
  yellowBg: 'rgba(250, 204, 21, 0.16)',
  yellowBorder: 'rgba(250, 204, 21, 0.85)',
  red: '#F87171',
  redBg: 'rgba(248, 113, 113, 0.16)',
  redBorder: 'rgba(248, 113, 113, 0.82)',
  green: '#34D399',
  greenBg: 'rgba(52, 211, 153, 0.18)',
  greenBorder: 'rgba(52, 211, 153, 0.90)',
  sendBlue: '#3B82F6',
} as const;

export const CELL_STYLE_MAP: Record<
  CellState,
  { bg: string; border: string; text: string; glow: string }
> = {
  default: {
    bg: '#131C2E',
    border: 'rgba(148, 163, 184, 0.35)',
    text: COLORS.text,
    glow: 'none',
  },
  yellow: {
    bg: COLORS.yellowBg,
    border: COLORS.yellowBorder,
    text: '#FEF08A',
    glow: '0 0 28px rgba(250, 204, 21, 0.32)',
  },
  red: {
    bg: COLORS.redBg,
    border: COLORS.redBorder,
    text: '#FECACA',
    glow: '0 0 24px rgba(248, 113, 113, 0.25)',
  },
  green: {
    bg: COLORS.greenBg,
    border: COLORS.greenBorder,
    text: '#A7F3D0',
    glow: '0 0 34px rgba(52, 211, 153, 0.42)',
  },
  blue: {
    bg: 'rgba(56, 189, 248, 0.18)',
    border: 'rgba(56, 189, 248, 0.90)',
    text: '#BAE6FD',
    glow: '0 0 30px rgba(56, 189, 248, 0.36)',
  },
  purple: {
    bg: 'rgba(129, 140, 248, 0.18)',
    border: 'rgba(129, 140, 248, 0.90)',
    text: '#C7D2FE',
    glow: '0 0 30px rgba(129, 140, 248, 0.36)',
  },
  orange: {
    bg: 'rgba(251, 146, 60, 0.18)',
    border: 'rgba(251, 146, 60, 0.90)',
    text: '#FED7AA',
    glow: '0 0 30px rgba(251, 146, 60, 0.36)',
  },
  dim: {
    bg: '#0E1420',
    border: 'rgba(100, 116, 139, 0.2)',
    text: '#64748B',
    glow: 'none',
  },
};

export const POINTER_COLOR_MAP: Record<string, string> = {
  L: '#38BDF8',
  R: '#F472B6',
  slow: '#FACC15',
  fast: '#34D399',
};

export const DEFAULT_DM_RECIPIENTS: DmRecipient[] = [
  {
    name: 'Krishna',
    initials: 'K',
    handle: '@krishna.dev',
    selected: false,
    accentColor: '#38BDF8',
  },
  {
    name: 'Hritik Suman',
    initials: 'HS',
    handle: '@hritik.suman',
    selected: true,
    accentColor: '#818CF8',
  },
  {
    name: 'Shreyashri',
    initials: 'S',
    handle: '@shreyashri',
    selected: false,
    accentColor: '#F472B6',
  },
  {
    name: 'Star lit',
    initials: 'SL',
    handle: '@starlit',
    selected: false,
    accentColor: '#FACC15',
  },
  {
    name: 'Deeptirtha',
    initials: 'D',
    handle: '@deeptirtha',
    selected: false,
    accentColor: '#34D399',
  },
  {
    name: 'Ajay Bhatia',
    initials: 'AB',
    handle: '@ajay.bhatia',
    selected: false,
    accentColor: '#FB923C',
  },
];

/**
 * Shared geometry calculator so ArrayStrip boxes and Pointer arrows always align.
 */
export function computeArrayLayout(count: number, containerWidth: number = SAFE_ZONE.CONTENT_WIDTH) {
  const safeCount = Math.max(count, 1);
  const gap = safeCount >= 7 ? 12 : 16;
  const maxBoxWidth = 128;
  const available = containerWidth - gap * (safeCount - 1);
  const boxWidth = Math.min(maxBoxWidth, Math.floor(available / safeCount));
  const boxHeight = Math.round(boxWidth * 1.02);
  const totalWidth = boxWidth * safeCount + gap * (safeCount - 1);
  const startX = (containerWidth - totalWidth) / 2;

  const getCenterX = (index: number) => startX + index * (boxWidth + gap) + boxWidth / 2;

  return {
    gap,
    boxWidth,
    boxHeight,
    totalWidth,
    startX,
    getCenterX,
  };
}
