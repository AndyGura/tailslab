// The draw order (`Object3D.renderOrder`) of what the 3D editors draw over the scene without a depth test: after
// every game's own draw orders (an NFS HP2 PC track's reach 3.5e6), before three's TransformControls gizmo (Infinity).
// The track lines first, then the handles shown through, then the selection's outlines shown through
export const OVERLAY_RENDER_ORDER = 1e9;
export const OVERLAY_HANDLES_RENDER_ORDER = OVERLAY_RENDER_ORDER + 1;
export const OVERLAY_OUTLINES_RENDER_ORDER = OVERLAY_RENDER_ORDER + 2;
