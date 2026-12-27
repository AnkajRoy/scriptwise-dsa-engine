import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';

export interface CodeSyncProps {
  filename: string;
  lines: string[];
  activeLines?: number[]; // 1-based line numbers
  stepFrame: number;
  containerWidth?: number;
}

const PY_KEYWORDS = new Set([
  'def',
  'while',
  'for',
  'in',
  'if',
  'elif',
  'else',
  'return',
  'and',
  'or',
  'not',
  'True',
  'False',
  'None',
  'len',
  'range',
]);

function highlightPythonLine(line: string): React.ReactNode {
  const commentIdx = line.indexOf('#');
  const codePart = commentIdx >= 0 ? line.slice(0, commentIdx) : line;
  const commentPart = commentIdx >= 0 ? line.slice(commentIdx) : '';

  const tokens = codePart.split(/(\s+|[(),:=<>+\-*/[\]])/);

  return (
    <>
      {tokens.map((tok, i) => {
        if (!tok) return null;
        if (PY_KEYWORDS.has(tok)) {
          return (
            <span key={i} style={{ color: '#C084FC', fontWeight: 600 }}>
              {tok}
            </span>
          );
        }
        if (/^\d+$/.test(tok)) {
          return (
            <span key={i} style={{ color: '#FACC15' }}>
              {tok}
            </span>
          );
        }
        if (['==', '<', '>', '<=', '>=', '=', '+', '-', '+=', '-='].includes(tok)) {
          return (
            <span key={i} style={{ color: '#38BDF8' }}>
              {tok}
            </span>
          );
        }
        if (tok === 'two_sum_sorted' || tok === 'brute_force') {
          return (
            <span key={i} style={{ color: '#60A5FA', fontWeight: 600 }}>
              {tok}
            </span>
          );
        }
        return (
          <span key={i} style={{ color: '#E2E8F0' }}>
            {tok}
          </span>
        );
      })}
      {commentPart && (
        <span style={{ color: '#64748B', fontStyle: 'italic' }}>{commentPart}</span>
      )}
    </>
  );
}

export const CodeSync: React.FC<CodeSyncProps> = ({
  filename,
  lines,
  activeLines = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
}) => {
  const { fps } = useVideoConfig();

  const highlightPulse = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 160 },
  });

  return (
    <div
      style={{
        width: containerWidth,
        borderRadius: 24,
        backgroundColor: COLORS.terminalBg,
        border: `1.5px solid ${COLORS.borderStrong}`,
        overflow: 'hidden',
        boxShadow: '0 24px 64px rgba(0, 0, 0, 0.55)',
      }}
    >
      {/* Terminal header */}
      <div
        style={{
          height: 52,
          paddingInline: 22,
          backgroundColor: COLORS.terminalHeader,
          borderBottom: `1px solid ${COLORS.border}`,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ width: 13, height: 13, borderRadius: '50%', backgroundColor: '#FF5F56' }} />
          <span style={{ width: 13, height: 13, borderRadius: '50%', backgroundColor: '#FFBD2E' }} />
          <span style={{ width: 13, height: 13, borderRadius: '50%', backgroundColor: '#27C93F' }} />
        </div>
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 20,
            fontWeight: 500,
            color: COLORS.textMuted,
          }}
        >
          {filename}
        </span>
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 16,
            color: COLORS.green,
            backgroundColor: COLORS.greenBg,
            padding: '4px 10px',
            borderRadius: 8,
            fontWeight: 600,
          }}
        >
          PY 3.12
        </span>
      </div>

      {/* Code lines */}
      <div
        style={{
          padding: '20px 0',
          display: 'flex',
          flexDirection: 'column',
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: lines.length > 12 ? 22 : 25,
          lineHeight: 1.56,
        }}
      >
        {lines.map((line, index) => {
          const lineNumber = index + 1;
          const isActive = activeLines.includes(lineNumber);
          return (
            <div
              key={lineNumber}
              style={{
                display: 'flex',
                alignItems: 'center',
                paddingInline: 20,
                paddingBlock: 2,
                position: 'relative',
                backgroundColor: isActive
                  ? `rgba(250, 204, 21, ${0.14 * Math.min(1, highlightPulse + 0.3)})`
                  : 'transparent',
                opacity: activeLines.length === 0 || isActive ? 1 : 0.45,
                borderLeft: isActive
                  ? `5px solid ${COLORS.yellow}`
                  : '5px solid transparent',
              }}
            >
              <span
                style={{
                  width: 44,
                  flexShrink: 0,
                  color: isActive ? COLORS.yellow : '#475569',
                  fontWeight: isActive ? 700 : 400,
                  userSelect: 'none',
                }}
              >
                {lineNumber}
              </span>
              <span style={{ whiteSpace: 'pre', flex: 1 }}>
                {highlightPythonLine(line)}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
