import React from 'react';
import { spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { POINTER_COLOR_MAP, computeArrayLayout } from '../constants';
import type { PointerSpec } from '../types';

export interface PointerProps {
  pointer: PointerSpec;
  arrayLength: number;
  containerWidth?: number;
  /** Local frame relative to the start of the active step */
  stepFrame: number;
  /** Offset if two pointers share the same index & position */
  stackOffset?: number;
}

export const Pointer: React.FC<PointerProps> = ({
  pointer,
  arrayLength,
  containerWidth,
  stepFrame,
  stackOffset = 0,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const layout = computeArrayLayout(arrayLength, containerWidth);
  const fromIndex = pointer.prevIndex ?? pointer.index;
  const toIndex = pointer.index;
  const fromX = layout.getCenterX(fromIndex);
  const toX = layout.getCenterX(toIndex);

  const glideProgress = spring({
    frame: stepFrame,
    fps,
    config: {
      damping: 16,
      stiffness: 150,
      mass: 0.75,
    },
  });

  const appearProgress = spring({
    frame,
    fps,
    config: { damping: 18, stiffness: 180 },
  });

  const x = fromX + (toX - fromX) * glideProgress;
  const bob = Math.sin((frame / fps) * Math.PI * 3.2) * 3.5;
  const position = pointer.position ?? 'top';
  const color = pointer.color ?? POINTER_COLOR_MAP[pointer.id] ?? '#38BDF8';
  const isTop = position === 'top';

  const pillWidth = Math.max(58, pointer.label.length * 18 + 30);
  const translateY = (isTop ? bob : -bob) + stackOffset * (isTop ? -48 : 48);

  return (
    <div
      style={{
        position: 'absolute',
        left: x - pillWidth / 2,
        ...(isTop ? { bottom: 0 } : { top: 0 }),
        width: pillWidth,
        display: 'flex',
        flexDirection: isTop ? 'column' : 'column-reverse',
        alignItems: 'center',
        transform: `translateY(${translateY}px) scale(${0.85 + 0.15 * appearProgress})`,
        opacity: Math.min(1, appearProgress),
        zIndex: 10,
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          padding: '6px 14px',
          borderRadius: 999,
          backgroundColor: `${color}26`,
          border: `2px solid ${color}`,
          color,
          fontFamily: "'JetBrains Mono', monospace",
          fontWeight: 700,
          fontSize: 22,
          letterSpacing: '0.02em',
          boxShadow: `0 0 18px ${color}40`,
          lineHeight: 1.1,
          whiteSpace: 'nowrap',
        }}
      >
        {pointer.label}
      </div>
      <svg
        width={26}
        height={22}
        viewBox="0 0 26 22"
        style={{
          marginTop: isTop ? 2 : 0,
          marginBottom: isTop ? 0 : 2,
          transform: isTop ? 'none' : 'rotate(180deg)',
          filter: `drop-shadow(0 0 8px ${color}80)`,
        }}
      >
        <path
          d="M13 21L3 8H9.5V1H16.5V8H23L13 21Z"
          fill={color}
        />
      </svg>
    </div>
  );
};
