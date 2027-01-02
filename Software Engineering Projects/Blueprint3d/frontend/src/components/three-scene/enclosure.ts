import { BufferAttribute, BufferGeometry } from 'three';
import type { FloorPlan, Point2D, Room, Wall } from '../../types/floorPlan';
import { pointInPolygon } from '../../utils/geometry2d';
const CELL = .15, PAD = 3;
const wallSegments = (walls: Wall[]) => walls.map(w => ({ ax: w.start.x, az: w.start.y, bx: w.end.x, bz: w.end.y, halfThickness: w.thickness / 2 }));
/**
* Everything the walls enclose, as strips [x, y, width], each CELL deep. Room
* outlines leave out wall tops, stairwells and spaces a drawing never named;
* without this they would be open to the sky and the ground.
*/
export function enclosedStrips(plan: Pick<FloorPlan, 'plot' | 'walls' | 'rooms'>, without: Room[] = []): [number, number, number][] {
  const walls = wallSegments(plan.walls), nx = Math.ceil(plan.plot.width / CELL) + PAD * 2, ny = Math.ceil(plan.plot.length / CELL) + PAD * 2;
  const OPEN = 0, WALL = 1, OUTSIDE = 2, cells = new Uint8Array(nx * ny), at = (i: number, j: number) => ({ x: (i - PAD + .5) * CELL, y: (j - PAD + .5) * CELL });
  const outdoor = plan.rooms.filter(r => r.outdoor);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const p = at(i, j);
    if (walls.some(w => { const dx = w.bx - w.ax, dy = w.bz - w.az, t = Math.max(0, Math.min(1, ((p.x - w.ax) * dx + (p.y - w.az) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(p.x - w.ax - t * dx, p.y - w.az - t * dy) < Math.max(w.halfThickness, CELL * .75); })) cells[j * nx + i] = WALL;
    else if (outdoor.some(r => pointInPolygon(p, r.boundary))) cells[j * nx + i] = OUTSIDE;
  }
  // The outside spreads in from the edge until it meets a wall.
  const queue = [0];
  cells[0] = OUTSIDE;
  while (queue.length) {
    const c = queue.pop()!, i = c % nx;
    for (const n of [i ? c - 1 : -1, i < nx - 1 ? c + 1 : -1, c - nx, c + nx]) if (n >= 0 && n < cells.length && cells[n] === OPEN) { cells[n] = OUTSIDE; queue.push(n); }
  }
  const inside = (i: number, j: number) => i >= 0 && j >= 0 && i < nx && j < ny && cells[j * nx + i] === OPEN;
  const left = (i: number, j: number) => without.some(r => [-.5, .5].some(a => [-.5, .5].some(b => { const p = at(i + a, j + b); return pointInPolygon(p, r.boundary); })));
  const covered = (i: number, j: number) => !left(i, j) && (inside(i, j) || (cells[j * nx + i] === WALL && [-1, 0, 1].some(a => [-1, 0, 1].some(b => inside(i + a, j + b)))));
  const strips: [number, number, number][] = [];
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    if (!covered(i, j)) continue;
    const start = i;
    while (i < nx && covered(i, j)) i++;
    strips.push([(start - PAD) * CELL, (j - PAD) * CELL, (i - start) * CELL]);
  }
  return strips;
}
/** The strips as one flat sheet with UVs in metres, facing up or down. */
export function sheet(strips: [number, number, number][], up: boolean) {
  const position: number[] = [], uv: number[] = [], normal: number[] = [];
  for (const [x, y, w] of strips) {
    const a = [x, y], b = [x + w, y], c = [x + w, y + CELL], d = [x, y + CELL];
    for (const [u, v] of up ? [a, c, b, a, d, c] : [a, b, c, a, c, d]) { position.push(u, 0, v); uv.push(u, v); normal.push(0, up ? 1 : -1, 0); }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(position), 3));
  geometry.setAttribute('normal', new BufferAttribute(new Float32Array(normal), 3));
  geometry.setAttribute('uv', new BufferAttribute(new Float32Array(uv), 2));
  return geometry;
}
/** Walls that close the step between a high ceiling and the lower roof around it, seen from both sides. */
export function step(boundary: Point2D[], from: number, to: number) {
  const position: number[] = [], normal: number[] = [], uv: number[] = [];
  boundary.forEach((p, i) => {
    const q = boundary[(i + 1) % boundary.length], length = Math.hypot(q.x - p.x, q.y - p.y);
    if (length < .001) return;
    // Just outside the outline, so a full-height wall standing there hides it.
    const nx = (q.y - p.y) / length, ny = (p.x - q.x) / length;
    const out = pointInPolygon({ x: (p.x + q.x) / 2 + nx * .01, y: (p.y + q.y) / 2 + ny * .01 }, boundary) ? -.02 : .02, ox = nx * out, oy = ny * out;
    const a = [p.x + ox, from, p.y + oy, 0, from], b = [q.x + ox, from, q.y + oy, length, from], c = [q.x + ox, to, q.y + oy, length, to], d = [p.x + ox, to, p.y + oy, 0, to];
    for (const [side, corners] of [[1, [a, c, b, a, d, c]], [-1, [a, b, c, a, c, d]]] as const) for (const v of corners) { position.push(v[0], v[1], v[2]); uv.push(v[3], v[4]); normal.push(nx * side, 0, ny * side); }
  });
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(position), 3));
  geometry.setAttribute('normal', new BufferAttribute(new Float32Array(normal), 3));
  geometry.setAttribute('uv', new BufferAttribute(new Float32Array(uv), 2));
  return geometry;
}
