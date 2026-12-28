import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS } from '../constants';

export interface CaptionBarProps {
  text: string;
  stepFrame: number;
  tone?: 'neutral' | 'yellow' | 'red' | 'green';
}

const ACCENT_BY_TONE = {
  neutral: COLORS.brandBlue,
  yellow: COLORS.yellow,
  red: COLORS.red,
  green: COLORS.green,
};

export const CaptionBar: React.FC<CaptionBarProps> = ({
  text,
  stepFrame,
  tone = 'neutral',
}) => {
  const { fps } = useVideoConfig();

  const pop = spring({
    frame: stepFrame,
    fps,
    config: { damping: 16, stiffness: 170 },
  });

  return (
    <div
      style={{
        width: '100%',
        padding: '22px 28px',
        borderRadius: 24,
        backgroundColor: 'rgba(13, 17, 23, 0.9)',
        border: `1.5px solid ${COLORS.borderStrong}`,
        borderLeft: `6px solid ${ACCENT_BY_TONE[tone] ?? ACCENT_BY_TONE.neutral}`,
        boxShadow: '0 16px 40px rgba(0, 0, 0, 0.45)',
        transform: `translateY(${(1 - pop) * 14}px)`,
        opacity: Math.min(1, pop + 0.25),
      }}
    >
      <div
        style={{
          fontFamily: "'Inter', sans-serif",
          fontSize: 30,
          fontWeight: 700,
          color: COLORS.text,
          lineHeight: 1.32,
          textAlign: 'center',
          letterSpacing: '-0.01em',
        }}
      >
        {text}
      </div>
    </div>
  );
};
