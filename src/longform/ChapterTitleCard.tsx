import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS } from '../constants';

export interface ChapterTitleCardProps {
  chapterLabel: string;
  title: string;
  subtitle?: string;
  episodeTitle: string;
  handle: string;
  series: string;
  stepFrame: number;
}

export const ChapterTitleCard: React.FC<ChapterTitleCardProps> = ({
  chapterLabel,
  title,
  subtitle,
  episodeTitle,
  handle,
  series,
  stepFrame,
}) => {
  const { fps } = useVideoConfig();

  const cardIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 15, stiffness: 130 },
  });

  const barGrow = spring({
    frame: Math.max(0, stepFrame - 4),
    fps,
    config: { damping: 18, stiffness: 110 },
  });

  return (
    <div
      style={{
        flex: 1,
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        textAlign: 'center',
        paddingInline: 120,
        transform: `translateY(${(1 - cardIn) * 32}px) scale(${0.96 + 0.04 * cardIn})`,
        opacity: Math.min(1, cardIn + 0.1),
      }}
    >
      <div
        style={{
          padding: '10px 26px',
          borderRadius: 999,
          backgroundColor: 'rgba(56, 189, 248, 0.15)',
          border: '2px solid rgba(56, 189, 248, 0.55)',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 22,
          fontWeight: 700,
          color: COLORS.brandBlue,
          letterSpacing: '0.12em',
          marginBottom: 28,
        }}
      >
        {chapterLabel}
      </div>

      <div
        style={{
          fontFamily: "'Inter', sans-serif",
          fontSize: 78,
          fontWeight: 800,
          color: COLORS.text,
          letterSpacing: '-0.03em',
          lineHeight: 1.08,
          maxWidth: 1400,
        }}
      >
        {title}
      </div>

      <div
        style={{
          width: Math.round(320 * Math.min(1, barGrow)),
          height: 6,
          borderRadius: 999,
          marginBlock: 32,
          background: 'linear-gradient(90deg, #38BDF8, #818CF8, #34D399)',
        }}
      />

      {subtitle && (
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 32,
            fontWeight: 500,
            color: COLORS.textMuted,
            maxWidth: 1180,
            lineHeight: 1.38,
          }}
        >
          {subtitle}
        </div>
      )}

      <div
        style={{
          marginTop: 54,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 21,
          color: COLORS.textDim,
          letterSpacing: '0.03em',
        }}
      >
        {episodeTitle} &nbsp;•&nbsp; {handle} • {series}
      </div>
    </div>
  );
};
