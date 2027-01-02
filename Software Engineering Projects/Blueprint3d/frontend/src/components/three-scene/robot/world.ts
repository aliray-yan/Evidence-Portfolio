import type { FloorPlan, Point2D, Room } from '../../../types/floorPlan';
import { polygonBounds, pointInPolygon, roomInteriorPoint } from '../../../utils/geometry2d';
import { buildCollisionSegments, resolveCircleAgainstWalls, type CollisionSegment } from '../collision';
import { nightstandSpots } from '../decorLayout';
/** What the robot bumps into, seen from above. */
export const ROBOT_RADIUS = .21;
interface Block { x: number; y: number; halfWidth: number; halfDepth: number; cos: number; sin: number; height: number }
export interface World { walls: CollisionSegment[]; blocks: Block[]; plan: FloorPlan }
const block = (p: Point2D, width: number, depth: number, rotation: number, height: number): Block => ({ x: p.x, y: p.y, halfWidth: width / 2, halfDepth: depth / 2, cos: Math.cos(rotation * Math.PI / 180), sin: Math.sin(rotation * Math.PI / 180), height });
/** Open doors, as they are drawn: hinged at one side of the opening and swung into the room. */
function doorLeaves(plan: FloorPlan): Block[] {
  return plan.doors.flatMap(door => {
    const wall = plan.walls.find(w => w.id === door.wallId);
    if (!wall || door.swing === 'none' || door.swing === 'sliding') return [];
    const angle = Math.atan2(wall.end.y - wall.start.y, wall.end.x - wall.start.x), side = door.swing === 'right' ? -1 : 1, open = (door.openAngle ?? 80) * Math.PI / 180;
    const middle = door.offset + door.width / 2 - side * (door.width / 2 - .037), length = door.width - .075, u = side * Math.cos(open), v = -Math.sin(open);
    const ux = Math.cos(angle), uy = Math.sin(angle), dx = u * ux - v * uy, dy = u * uy + v * ux;
    return [block({ x: wall.start.x + ux * middle + dx * length / 2, y: wall.start.y + uy * middle + dy * length / 2 }, length, .05, Math.atan2(dy, dx) * 180 / Math.PI, door.height)];
  });
}
export function buildWorld(plan: FloorPlan, furnished: boolean): World {
  const blocks = [
    ...doorLeaves(plan),
    ...plan.columns.map(c => block(c.position, c.width, c.depth, 0, c.height)),
    ...plan.stairs.map(s => { const { width, length } = polygonBounds(s.boundary); return block({ x: Math.min(...s.boundary.map(p => p.x)) + width / 2, y: Math.min(...s.boundary.map(p => p.y)) + length / 2 }, width, length, s.rotation ?? 0, s.height ?? 2.8); }),
  ];
  if (furnished)
    blocks.push(...(plan.furniture ?? []).map(f => block(f.position, f.width, f.depth, f.rotation, f.height)), ...nightstandSpots(plan).map(n => block(n.position, .42, .4, n.rotation, .8)));
  return { walls: buildCollisionSegments(plan), blocks, plan };
}
/** Moves a circle out of anything solid. A few passes settle corners between two obstacles. */
export function pushOut(world: World, p: Point2D, radius = ROBOT_RADIUS): Point2D {
  let { x, y } = p;
  for (let pass = 0; pass < 3; pass++) {
    const clear = resolveCircleAgainstWalls({ x, z: y, radius }, world.walls);
    x = clear.x; y = clear.z;
    for (const b of world.blocks) {
      const dx = x - b.x, dy = y - b.y, u = dx * b.cos + dy * b.sin, v = -dx * b.sin + dy * b.cos;
      const nu = Math.max(-b.halfWidth, Math.min(b.halfWidth, u)), nv = Math.max(-b.halfDepth, Math.min(b.halfDepth, v));
      let mu = 0, mv = 0;
      const gap = Math.hypot(u - nu, v - nv);
      if (gap >= radius) continue;
      if (gap > 1e-6) { mu = (u - nu) * (radius / gap - 1); mv = (v - nv) * (radius / gap - 1); }
      else { // centre inside: leave by the nearest side
        const outU = b.halfWidth - Math.abs(u) + radius, outV = b.halfDepth - Math.abs(v) + radius;
        if (outU < outV) mu = (Math.sign(u) || 1) * outU; else mv = (Math.sign(v) || 1) * outV;
      }
      x += mu * b.cos - mv * b.sin; y += mu * b.sin + mv * b.cos;
    }
  }
  return { x, y };
}
/** The open spot nearest the middle of a room, or null when it is full. */
export function openSpot(world: World, room: Room, radius = ROBOT_RADIUS + .06): Point2D | null {
  const middle = roomInteriorPoint(room.boundary), { width, length } = polygonBounds(room.boundary), x0 = Math.min(...room.boundary.map(p => p.x)), y0 = Math.min(...room.boundary.map(p => p.y));
  const nx = Math.max(6, Math.round(width / .2)), ny = Math.max(6, Math.round(length / .2));
  let best: Point2D | null = null, nearest = Infinity;
  for (let i = 0; i <= nx; i++) for (let j = 0; j <= ny; j++) {
    const p = { x: x0 + width * i / nx, y: y0 + length * j / ny }, far = Math.hypot(p.x - middle.x, p.y - middle.y);
    if (far >= nearest || !pointInPolygon(p, room.boundary)) continue;
    const q = pushOut(world, p, radius);
    if (Math.hypot(q.x - p.x, q.y - p.y) < .001) { best = p; nearest = far; }
  }
  return best;
}
/** How far a camera can stand from `from` in a direction before something as tall as it is in the way. */
export function clearDistance(world: World, from: Point2D, dx: number, dy: number, wanted: number, height: number): number {
  let reach = wanted;
  const hit = (ax: number, ay: number, bx: number, by: number, pad: number) => {
    const ex = bx - ax, ey = by - ay, d = dx * ey - dy * ex;
    if (Math.abs(d) < 1e-9) return;
    const t = ((ax - from.x) * ey - (ay - from.y) * ex) / d, s = ((ax - from.x) * dy - (ay - from.y) * dx) / d;
    if (t > 0 && s >= -.02 && s <= 1.02) reach = Math.min(reach, t - pad / Math.max(.35, Math.abs(d) / Math.hypot(ex, ey)));
  };
  for (const w of world.walls) hit(w.ax, w.az, w.bx, w.bz, w.halfThickness + .12);
  for (const b of world.blocks) if (b.height > height) {
    const corner = (u: number, v: number) => [b.x + u * b.halfWidth * b.cos - v * b.halfDepth * b.sin, b.y + u * b.halfWidth * b.sin + v * b.halfDepth * b.cos] as const;
    const c = [corner(-1, -1), corner(1, -1), corner(1, 1), corner(-1, 1)];
    c.forEach((p, i) => { const q = c[(i + 1) % 4]; hit(p[0], p[1], q[0], q[1], .12); });
  }
  return Math.max(.45, reach);
}
/** One battery for every indoor room the robot can walk to. Rooms without a usable door are left out. */
export function batterySpots(world: World): { id: string; x: number; y: number }[] {
  const { plan } = world, step = .1, pad = 10, nx = Math.ceil(plan.plot.width / step) + pad * 2, ny = Math.ceil(plan.plot.length / step) + pad * 2;
  // Mark where the robot fits, then number the areas that are joined up.
  const FREE = -1, BLOCKED = -2, area = new Int32Array(nx * ny), at = (c: number) => ({ x: (c % nx - pad) * step, y: (Math.floor(c / nx) - pad) * step });
  for (let c = 0; c < area.length; c++) { const p = at(c), q = pushOut(world, p); area[c] = Math.hypot(p.x - q.x, p.y - q.y) > .03 ? BLOCKED : FREE; }
  let areas = 0;
  for (let c = 0; c < area.length; c++) {
    if (area[c] !== FREE) continue;
    const queue = [c];
    area[c] = areas;
    while (queue.length) {
      const here = queue.pop()!, i = here % nx;
      for (const next of [i ? here - 1 : -1, i < nx - 1 ? here + 1 : -1, here - nx, here + nx])
        if (next >= 0 && next < area.length && area[next] === FREE) { area[next] = areas; queue.push(next); }
    }
    areas++;
  }
  // In each room, the place nearest the middle for every area that enters it.
  const rooms = plan.rooms.filter(r => !r.outdoor).map(r => {
    const middle = roomInteriorPoint(r.boundary), nearest = new Map<number, { x: number; y: number; far: number }>();
    for (let c = 0; c < area.length; c++) {
      if (area[c] < 0) continue;
      const p = at(c), far = Math.hypot(p.x - middle.x, p.y - middle.y);
      if (far < (nearest.get(area[c])?.far ?? Infinity) && pointInPolygon(p, r.boundary)) nearest.set(area[c], { ...p, far });
    }
    return { id: r.id, nearest };
  });
  let best = -1, most = 0;
  for (let a = 0; a < areas; a++) { const count = rooms.filter(r => r.nearest.has(a)).length; if (count > most) { most = count; best = a; } }
  return rooms.flatMap(r => { const p = r.nearest.get(best); return p ? [{ id: r.id, x: p.x, y: p.y }] : []; });
}
