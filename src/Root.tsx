import React from 'react';
import { Composition, Still, staticFile } from 'remotion';
import defaultTimelineJson from '../public/timeline.json';
import { CoverCard } from './components/CoverCard';
import { VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH } from './constants';
import { ScriptWiseShort } from './ScriptWiseShort';
import type { TimelineData } from './types';

const fallbackTimeline = defaultTimelineJson as TimelineData;

async function fetchLiveTimeline(currentTimeline: TimelineData): Promise<TimelineData> {
  try {
    const res = await fetch(staticFile('timeline.json'));
    if (res.ok) {
      return (await res.json()) as TimelineData;
    }
  } catch {
    // Fall back to statically bundled timeline.json
  }
  return currentTimeline;
}

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ScriptWiseShort"
        component={ScriptWiseShort as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={fallbackTimeline.durationInFrames}
        fps={fallbackTimeline.fps || VIDEO_FPS}
        width={fallbackTimeline.width || VIDEO_WIDTH}
        height={fallbackTimeline.height || VIDEO_HEIGHT}
        defaultProps={{
          timeline: fallbackTimeline,
          showSafeZones: false,
        }}
        calculateMetadata={async ({ props }) => {
          const currentTimeline = (props.timeline as TimelineData | undefined) ?? fallbackTimeline;
          const liveTimeline = await fetchLiveTimeline(currentTimeline);
          return {
            durationInFrames: liveTimeline.durationInFrames,
            fps: liveTimeline.fps || VIDEO_FPS,
            width: liveTimeline.width || VIDEO_WIDTH,
            height: liveTimeline.height || VIDEO_HEIGHT,
            props: {
              ...props,
              timeline: liveTimeline,
            },
          };
        }}
      />

      <Still
        id="CoverCard"
        component={CoverCard as unknown as React.FC<Record<string, unknown>>}
        width={VIDEO_WIDTH}
        height={VIDEO_HEIGHT}
        defaultProps={{
          timeline: fallbackTimeline,
        }}
        calculateMetadata={async ({ props }) => {
          const currentTimeline = (props.timeline as TimelineData | undefined) ?? fallbackTimeline;
          const liveTimeline = await fetchLiveTimeline(currentTimeline);
          return {
            width: liveTimeline.width || VIDEO_WIDTH,
            height: liveTimeline.height || VIDEO_HEIGHT,
            props: {
              ...props,
              timeline: liveTimeline,
            },
          };
        }}
      />
    </>
  );
};
