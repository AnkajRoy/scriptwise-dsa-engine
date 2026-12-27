import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, DEFAULT_DM_RECIPIENTS, SAFE_ZONE } from '../constants';
import type { DmRecipient } from '../types';

export interface ScriptWiseOutroProps {
  handle?: string;
  series?: string;
  ctaText?: string;
  recipients?: DmRecipient[];
  stepFrame: number;
  containerWidth?: number;
}

export const ScriptWiseOutro: React.FC<ScriptWiseOutroProps> = ({
  handle = '@stackbyankaj',
  series = 'ScriptWise',
  ctaText = 'Save this & send to your DSA buddy 🚀',
  recipients = DEFAULT_DM_RECIPIENTS,
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
}) => {
  const { fps } = useVideoConfig();

  const cardIn = spring({
    frame: stepFrame,
    fps,
    config: { damping: 14, stiffness: 150 },
  });

  const sheetIn = spring({
    frame: Math.max(0, stepFrame - 8),
    fps,
    config: { damping: 15, stiffness: 130 },
  });

  const sendPulse = spring({
    frame: Math.max(0, stepFrame - 24),
    fps,
    config: { damping: 10, stiffness: 180 },
  });

  const selectedCount = recipients.filter((r) => r.selected).length;

  return (
    <div
      style={{
        width: containerWidth,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: 28,
      }}
    >
      {/* Brand card */}
      <div
        style={{
          width: '100%',
          padding: '34px 32px',
          borderRadius: 30,
          background: 'linear-gradient(135deg, rgba(56,189,248,0.16), rgba(129,140,248,0.16))',
          border: '2px solid rgba(129, 140, 248, 0.55)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.5)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          textAlign: 'center',
          transform: `translateY(${(1 - cardIn) * 28}px) scale(${0.94 + 0.06 * cardIn})`,
          opacity: Math.min(1, cardIn + 0.15),
        }}
      >
        <div
          style={{
            width: 84,
            height: 84,
            borderRadius: 24,
            background: 'linear-gradient(135deg, #38BDF8, #818CF8)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontFamily: "'JetBrains Mono', monospace",
            fontWeight: 800,
            fontSize: 34,
            color: '#07090F',
            marginBottom: 18,
            boxShadow: '0 12px 32px rgba(56, 189, 248, 0.35)',
          }}
        >
          {'</>'}
        </div>

        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 40,
            fontWeight: 800,
            color: COLORS.text,
            letterSpacing: '-0.02em',
          }}
        >
          {handle} • {series}
        </div>

        <div
          style={{
            marginTop: 10,
            fontFamily: "'Inter', sans-serif",
            fontSize: 25,
            color: COLORS.textMuted,
            fontWeight: 500,
          }}
        >
          {ctaText}
        </div>
      </div>

      {/* DM Share Sheet (initial circles only, no photos) */}
      <div
        style={{
          width: '100%',
          borderRadius: 34,
          backgroundColor: '#121826',
          border: `1.5px solid ${COLORS.borderStrong}`,
          padding: '22px 28px 30px',
          boxShadow: '0 28px 70px rgba(0, 0, 0, 0.6)',
          transform: `translateY(${(1 - sheetIn) * 60}px)`,
          opacity: Math.min(1, sheetIn + 0.1),
        }}
      >
        {/* Drag handle */}
        <div
          style={{
            width: 72,
            height: 6,
            borderRadius: 999,
            backgroundColor: 'rgba(148, 163, 184, 0.45)',
            margin: '0 auto 20px',
          }}
        />

        {/* Sheet header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: 18,
          }}
        >
          <span
            style={{
              fontFamily: "'Inter', sans-serif",
              fontSize: 26,
              fontWeight: 700,
              color: COLORS.text,
            }}
          >
            Share via DM
          </span>
          <span
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 18,
              color: COLORS.brandBlue,
              fontWeight: 600,
            }}
          >
            {selectedCount} selected
          </span>
        </div>

        {/* Fake search input */}
        <div
          style={{
            width: '100%',
            padding: '14px 20px',
            borderRadius: 16,
            backgroundColor: '#0A0F1A',
            border: `1px solid ${COLORS.border}`,
            fontFamily: "'Inter', sans-serif",
            fontSize: 21,
            color: COLORS.textDim,
            marginBottom: 26,
          }}
        >
          Search friends...
        </div>

        {/* 3x2 grid of initial circles (no photos) */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            gap: '26px 16px',
            marginBottom: 30,
          }}
        >
          {recipients.map((person, idx) => {
            const pop = spring({
              frame: Math.max(0, stepFrame - 12 - idx * 3),
              fps,
              config: { damping: 14, stiffness: 180 },
            });
            const isSelected = Boolean(person.selected);

            return (
              <div
                key={person.name}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 10,
                  transform: `scale(${0.8 + 0.2 * pop})`,
                  opacity: Math.min(1, pop + 0.15),
                }}
              >
                <div style={{ position: 'relative' }}>
                  <div
                    style={{
                      width: 112,
                      height: 112,
                      borderRadius: '50%',
                      padding: 4,
                      background: isSelected
                        ? `linear-gradient(135deg, ${COLORS.sendBlue}, ${COLORS.brandBlue})`
                        : 'transparent',
                      border: isSelected ? 'none' : `2px solid ${COLORS.border}`,
                      boxShadow: isSelected
                        ? '0 0 28px rgba(59, 130, 246, 0.55)'
                        : 'none',
                    }}
                  >
                    <div
                      style={{
                        width: '100%',
                        height: '100%',
                        borderRadius: '50%',
                        backgroundColor: `${person.accentColor}28`,
                        border: `2px solid ${person.accentColor}90`,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        fontFamily: "'Inter', sans-serif",
                        fontSize: person.initials.length > 1 ? 34 : 40,
                        fontWeight: 800,
                        color: person.accentColor,
                        letterSpacing: '0.02em',
                      }}
                    >
                      {person.initials}
                    </div>
                  </div>

                  {isSelected && (
                    <div
                      style={{
                        position: 'absolute',
                        right: 2,
                        bottom: 2,
                        width: 34,
                        height: 34,
                        borderRadius: '50%',
                        backgroundColor: COLORS.sendBlue,
                        border: '3px solid #121826',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: '#FFFFFF',
                        fontSize: 18,
                        fontWeight: 900,
                      }}
                    >
                      ✓
                    </div>
                  )}
                </div>

                <span
                  style={{
                    fontFamily: "'Inter', sans-serif",
                    fontSize: 22,
                    fontWeight: isSelected ? 700 : 500,
                    color: isSelected ? COLORS.text : COLORS.textMuted,
                    textAlign: 'center',
                    lineHeight: 1.2,
                  }}
                >
                  {person.name}
                </span>
              </div>
            );
          })}
        </div>

        {/* Send button */}
        <div
          style={{
            width: '100%',
            padding: '20px 0',
            borderRadius: 18,
            background: 'linear-gradient(90deg, #2563EB, #3B82F6)',
            color: '#FFFFFF',
            textAlign: 'center',
            fontFamily: "'Inter', sans-serif",
            fontSize: 28,
            fontWeight: 800,
            letterSpacing: '0.01em',
            boxShadow: '0 14px 32px rgba(59, 130, 246, 0.4)',
            transform: `scale(${0.97 + 0.03 * Math.sin(Math.min(1, sendPulse) * Math.PI)})`,
          }}
        >
          Send to {recipients.find((r) => r.selected)?.name ?? 'Friend'}
        </div>
      </div>
    </div>
  );
};
