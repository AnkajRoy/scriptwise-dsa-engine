import React from 'react';
import { SAFE_ZONE, VIDEO_HEIGHT, VIDEO_WIDTH } from '../constants';

export interface SafeZoneFrameProps {
  children: React.ReactNode;
  showGuides?: boolean;
}

/**
 * Enforces YouTube Shorts / Instagram Reels mobile safe margins:
 * top 160px, bottom 220px, left 64px, right 64px.
 */
export const SafeZoneFrame: React.FC<SafeZoneFrameProps> = ({
  children,
  showGuides = false,
}) => {
  return (
    <div
      style={{
        position: 'absolute',
        width: VIDEO_WIDTH,
        height: VIDEO_HEIGHT,
        top: 0,
        left: 0,
        boxSizing: 'border-box',
        paddingTop: SAFE_ZONE.TOP,
        paddingBottom: SAFE_ZONE.BOTTOM,
        paddingLeft: SAFE_ZONE.LEFT,
        paddingRight: SAFE_ZONE.RIGHT,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        overflow: 'hidden',
      }}
    >
      {children}
      {showGuides && (
        <div
          style={{
            position: 'absolute',
            top: SAFE_ZONE.TOP,
            bottom: SAFE_ZONE.BOTTOM,
            left: SAFE_ZONE.LEFT,
            right: SAFE_ZONE.RIGHT,
            border: '2px dashed rgba(248, 113, 113, 0.7)',
            pointerEvents: 'none',
            zIndex: 999,
          }}
        />
      )}
    </div>
  );
};
