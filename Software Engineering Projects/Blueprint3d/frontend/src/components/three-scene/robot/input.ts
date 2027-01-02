/** The on-screen stick writes here; the robot reads it every frame. x is right, y is forward, both -1 to 1. */
export const stick = { x: 0, y: 0, jump: false };
/** True while something other than the camera is moving, when a refined still picture would smear. */
export const motion = { busy: false };
