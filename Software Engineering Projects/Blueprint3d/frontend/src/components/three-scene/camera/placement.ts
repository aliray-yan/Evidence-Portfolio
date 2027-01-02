import { Vector3 } from 'three';
import type { FloorPlan, Room } from '../../../types/floorPlan';
import { pointInPolygon, polygonBounds, roomInteriorPoint } from '../../../utils/geometry2d';
import { buildWorld, clearDistance, pushOut } from '../robot/world';
const FROM = new Vector3(.56, .62, .55).normalize();
/** Where to stand, and what to look at, so the whole house fills the overview at this shape of window. */
export function overviewPlacement(plan: FloorPlan, aspect: number): { position: [number, number, number]; target: [number, number, number] } {
  const { width, length } = plan.plot, tan = Math.tan(Math.PI / 8) * .9, margin = .8;
  const right = new Vector3(0, 1, 0).cross(FROM).normalize(), up = FROM.clone().cross(right);
  const corners = [-margin, width + margin].flatMap(x => [-margin, length + margin].flatMap(z => [0, 1.8].map(y => new Vector3(x, y, z))));
  const target = new Vector3(width / 2, .6, length / 2);
  let distance = 1;
  // Fit the corners, then recentre on what the perspective made of them.
  for (let i = 0; i < 4; i++) {
    const seen = corners.map(c => { const v = c.clone().sub(target); return { x: v.dot(right), y: v.dot(up), near: v.dot(FROM) }; });
    distance = Math.max(...seen.map(s => s.near + Math.max(Math.abs(s.x) / (tan * aspect), Math.abs(s.y) / tan)));
    const xs = seen.map(s => s.x / (distance - s.near)), ys = seen.map(s => s.y / (distance - s.near));
    target.addScaledVector(right, (Math.max(...xs) + Math.min(...xs)) / 2 * distance).addScaledVector(up, (Math.max(...ys) + Math.min(...ys)) / 2 * distance);
  }
  return { position: target.clone().addScaledVector(FROM, distance).toArray(), target: target.toArray() };
}
/** The spot in a room, and the direction from it, that takes in most of the room and its furniture. */
export function roomView(plan: FloorPlan, room: Room): { x: number; y: number; dx: number; dy: number } {
  const world = buildWorld(plan, true), middle = roomInteriorPoint(room.boundary), { width, length } = polygonBounds(room.boundary);
  const x0 = Math.min(...room.boundary.map(p => p.x)), y0 = Math.min(...room.boundary.map(p => p.y));
  const items = (plan.furniture ?? []).filter(f => pointInPolygon(f.position, room.boundary));
  // Eye level passes over beds and sofas, so only tall things are in the way.
  const tall = { ...world, blocks: world.blocks.filter(b => b.height > 1.1) };
  const sees = (a: { x: number; y: number }, b: { x: number; y: number }) => { const d = Math.hypot(b.x - a.x, b.y - a.y); return d < .5 || clearDistance({ ...world, blocks: [] }, a, (b.x - a.x) / d, (b.y - a.y) / d, d, 1.1) > d - .25; };
  let best = { x: middle.x, y: middle.y, dx: -.707, dy: -.707 }, most = -Infinity;
  for (let i = 1; i < 10; i++) for (let j = 1; j < 10; j++) {
    const p = { x: x0 + width * i / 10, y: y0 + length * j / 10 }, q = pushOut(tall, p, .38);
    // Being pushed off a wall must not put us on its far side.
    if (!pointInPolygon(p, room.boundary) || !pointInPolygon(q, room.boundary) || pushOut(tall, q, .3).x !== q.x || !sees(q, middle)) continue;
    for (let k = 0; k < 16; k++) {
      const a = k * Math.PI / 8, dx = Math.sin(a), dy = Math.cos(a);
      let score = 0;
      for (const turn of [-.55, -.28, 0, .28, .55]) score += Math.min(6, clearDistance(tall, q, Math.sin(a + turn), Math.cos(a + turn), 6, 1.1)) * .5;
      for (const f of items) {
        const u = f.position.x - q.x, v = f.position.y - q.y, away = Math.hypot(u, v), ahead = (u * dx + v * dy) / (away || 1);
        if (ahead > .7 && away < 1.6 && f.height > .8) score -= 2.5; // it would fill the picture
        if (ahead > .8 && away > 1 && clearDistance(tall, q, u / away, v / away, away, Math.max(1.1, f.height)) > away - Math.max(f.width, f.depth)) score += 1 + Math.min(1.5, f.width * f.depth);
      }
      if (score > most) { most = score; best = { ...q, dx, dy }; }
    }
  }
  return best;
}
