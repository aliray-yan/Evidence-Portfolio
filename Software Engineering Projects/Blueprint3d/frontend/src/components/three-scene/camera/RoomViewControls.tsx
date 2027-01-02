import { OrbitControls } from '@react-three/drei';
import { useMemo } from 'react';
import { roomView } from './placement';
import { EYE_HEIGHT } from '../geometry';
import type { FloorPlan, Room } from '../../../types/floorPlan';
interface RoomViewControlsProps {
  plan: FloorPlan;
  room: Room;
}
/**
* "Enter a room and look around 360°" (spec Step 7) — rotation only, no
* pan/zoom. OrbitControls fundamentally orbits the camera around a target
* at some distance; locking that distance to a hair's width turns
* "orbiting" into "standing at one point and turning your head," which is
* what this mode is going for without the pointer-lock first-person
* controller Phase 9 adds.
*/
export function RoomViewControls({ plan, room }: RoomViewControlsProps) {
  const view = useMemo(() => roomView(plan, room), [plan, room]);
  const target: [
    number,
    number,
    number
  ] = [view.x + view.dx * 0.0097, EYE_HEIGHT - 0.0022, view.y + view.dy * 0.0097];
  return (<OrbitControls target={target} enableZoom={false} enablePan={false} minDistance={0.01} maxDistance={0.01}/>);
}
