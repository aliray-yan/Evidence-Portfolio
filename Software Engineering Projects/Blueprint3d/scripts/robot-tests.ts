import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { SAMPLES } from '../frontend/src/data/samples';
import { prepareForViewer } from '../frontend/src/utils/staging';
import { pointInPolygon, roomInteriorPoint } from '../frontend/src/utils/geometry2d';
import { batterySpots, buildWorld, pushOut } from '../frontend/src/components/three-scene/robot/world';
import { roomView } from '../frontend/src/components/three-scene/camera/placement';
import { enclosedStrips } from '../frontend/src/components/three-scene/enclosure';
import type { FloorPlan } from '../frontend/src/types/floorPlan';
const holes = (plan: FloorPlan) => { const strips = enclosedStrips(plan); return plan.rooms.filter(r => !r.outdoor).filter(r => { const p = roomInteriorPoint(r.boundary); return !strips.some(([x, y, w]) => p.x >= x && p.x <= x + w && p.y >= y && p.y <= y + .15); }).map(r => r.name); };
const plans: [string, FloorPlan, string[]][] = [
  ...SAMPLES.map((s): [string, FloorPlan, string[]] => [s.id, s.plan, []]),
  // The retraced drawing has this door opening onto a parallel wall, so nobody can walk through it.
  ['reference', JSON.parse(await readFile('frontend/public/reference/map1-retraced.json', 'utf8')), ['Servant bath']],
];
for (const [name, raw, closed] of plans) {
  const plan = prepareForViewer(raw), world = buildWorld(plan, true), rooms = plan.rooms.filter(r => !r.outdoor), spots = batterySpots(world);
  assert.deepEqual(rooms.filter(r => !spots.some(s => s.id === r.id)).map(r => r.name), closed, `${name}: rooms the robot cannot walk to`);
  for (const s of spots) assert.ok(pointInPolygon(s, plan.rooms.find(r => r.id === s.id)!.boundary));
  for (const room of rooms) assert.ok(pointInPolygon(roomView(plan, room), room.boundary), `${name}: the ${room.name} view stands outside the room`);
  assert.deepEqual(holes(plan), [], `${name}: rooms left without a roof`);
  // A straight run at any speed the robot has must end in front of a wall, never beyond it.
  const house = plan.plot, start = spots[0];
  const noDoors = buildWorld({ ...plan, doors: [], furniture: [] }, false);
  for (let k = 0; k < 24; k++) {
    let p = { x: start.x, y: start.y };
    for (let i = 0; i < 400; i++) p = pushOut(noDoors, { x: p.x + Math.sin(k * Math.PI / 12) * .08, y: p.y + Math.cos(k * Math.PI / 12) * .08 });
    assert.ok(p.x > 0 && p.y > 0 && p.x < house.width && p.y < house.length, `${name}: the robot went through a wall`);
  }
  console.log(`PASS robot: ${name}, ${spots.length} of ${rooms.length} rooms walkable, solid walls, room views inside.`);
}
