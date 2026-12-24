// One set of springs for the whole interface. They are critically damped: a
// panel arrives and stops, it never overshoots or wobbles.
/** Indicators, tabs and small controls. */
export const SNAP={type:'spring',bounce:0,visualDuration:.18};
/** Panels, popovers and sheets. */
export const MOVE={type:'spring',bounce:0,visualDuration:.26};
/** Large surfaces and long travel. */
export const GLIDE={type:'spring',bounce:0,visualDuration:.42};
/** Values that follow the pointer (tilt, light). */
export const FOLLOW={stiffness:320,damping:36};
/** Slow parallax behind the pointer. */
export const DRIFT={stiffness:80,damping:18};
