import React from 'react';
import { Composition, staticFile } from 'remotion';
import defaultTimelineJson from '../public/timeline.json';
import { VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH } from './constants';
import { ScriptWiseShort } from './ScriptWiseShort';
import type { TimelineData } from './types';

const fallbackTimeline = defaultTimelineJson as TimelineData;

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
          try {
            const res = await fetch(staticFile('timeline.json'));
            if (res.ok) {
              const liveTimeline = (await res.json()) as TimelineData;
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
            }
          } catch {
            // Fall back to statically bundled timeline.json
          }
          return {
            durationInFrames: currentTimeline.durationInFrames,
            fps: currentTimeline.fps || VIDEO_FPS,
            width: currentTimeline.width || VIDEO_WIDTH,
            height: currentTimeline.height || VIDEO_HEIGHT,
            props,
          };
        }}
      />
    </>
  );
};
