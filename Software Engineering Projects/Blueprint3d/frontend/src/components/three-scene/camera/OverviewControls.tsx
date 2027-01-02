import { useMemo } from 'react';
import { useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import type { FloorPlan } from '../../../types/floorPlan';
import { overviewPlacement } from './placement';
interface OverviewControlsProps {
  plan: FloorPlan;
  centre: [number, number, number];
  radius: number;
  top?: boolean;
}
/** Rotate, zoom, pan around the whole house — Step 6A of the spec. */
export function OverviewControls({ plan, centre, radius, top = false }: OverviewControlsProps) {
  const aspect = useThree(s => s.size.width / Math.max(1, s.size.height)), { width, length } = plan.plot;
  // Only the plot decides the framing: editing a wall or chair must not move the camera.
  // oxlint-disable-next-line react/exhaustive-deps
  const target = useMemo(() => top ? centre : overviewPlacement(plan, aspect).target, [top, aspect, width, length]);
  return (<OrbitControls makeDefault enableRotate={!top} target={target} minDistance={radius * 0.3} maxDistance={radius * 8} maxPolarAngle={top ? Math.PI / 2 : Math.PI / 2 - 0.02}/>);
}
