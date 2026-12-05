import React from 'react';
import {AbsoluteFill, Composition, Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

// Studio-authored smoke composition. Replace the subject and timed emphasis for a real insert.
const Insert: React.FC = () => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame, fps, config: {damping: 18}});
  const emphasis = interpolate(frame, [24, 48], [0, 1], {
    easing: Easing.inOut(Easing.cubic), extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  return <AbsoluteFill style={{background: 'radial-gradient(at 20% 20%, #23364b, #09131e)',
    color: '#f3eee2', justifyContent: 'center', alignItems: 'center', fontFamily: 'sans-serif'}}>
    <div style={{opacity: enter, transform: `translateY(${(1 - enter) * 36}px)`, fontSize: 64,
      position: 'relative', padding: 36}}>
      Follow the evidence
      <svg style={{position: 'absolute', inset: 0, width: '100%', height: '100%'}} viewBox="0 0 700 150">
        <ellipse cx="350" cy="76" rx="330" ry="64" fill="none" stroke="#efb44e" strokeWidth="6"
          pathLength="1" strokeDasharray="1" strokeDashoffset={1 - emphasis}/>
      </svg>
    </div>
  </AbsoluteFill>;
};
export const Root: React.FC = () => <Composition id="StudioInsert" component={Insert}
  durationInFrames={60} fps={30} width={1280} height={720}/>;
