import React from "react";
import {registerRoot, Composition, useCurrentFrame} from "remotion";
const MovingBar = () => React.createElement("div", {
  style:{width:60,height:180,background:"#fca312",marginLeft:useCurrentFrame()*22}
});
registerRoot(() => React.createElement(Composition,{
  id:"Check", component: MovingBar, durationInFrames:12, fps:24, width:320, height:180
}));
