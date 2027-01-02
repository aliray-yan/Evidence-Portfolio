import type { FloorPlan, Furniture, Point2D } from '../../types/floorPlan';
import { pointInPolygon, polygonBounds, roomInteriorPoint } from '../../utils/geometry2d';
import { wallLength } from './geometry';
/** A point given in a piece of furniture's own axes, on the plan. */
export const local = (item: Furniture, x: number, z: number): Point2D => { const r = item.rotation * Math.PI / 180; return { x: item.position.x + x * Math.cos(r) - z * Math.sin(r), y: item.position.y + x * Math.sin(r) + z * Math.cos(r) }; };
const inside = (item: Furniture, p: Point2D, margin: number) => { const r = -item.rotation * Math.PI / 180, dx = p.x - item.position.x, dy = p.y - item.position.y; return Math.abs(dx * Math.cos(r) - dy * Math.sin(r)) < item.width / 2 + margin && Math.abs(dx * Math.sin(r) + dy * Math.cos(r)) < item.depth / 2 + margin; };
/** Free places for a nightstand on either side of each bed. */
export function nightstandSpots(plan: FloorPlan): { id: string; position: Point2D; rotation: number }[] {
  const items = plan.furniture ?? [];
  const doors = plan.doors.flatMap(o => { const w = plan.walls.find(w => w.id === o.wallId); if (!w) return []; const t = (o.offset + o.width / 2) / wallLength(w); return [{ x: w.start.x + (w.end.x - w.start.x) * t, y: w.start.y + (w.end.y - w.start.y) * t, reach: o.width / 2 + .3 }]; });
  return items.filter(i => i.kind === 'bed').flatMap(bed => {
    const room = plan.rooms.find(r => pointInPolygon(bed.position, r.boundary));
    if (!room) return [];
    return [-1, 1].flatMap(side => {
      const z = -bed.depth / 2 + .24, position = local(bed, side * (bed.width / 2 + .29), z), edge = local(bed, side * (bed.width / 2 + .52), z);
      const blocked = !pointInPolygon(position, room.boundary) || !pointInPolygon(edge, room.boundary) || doors.some(d => Math.hypot(d.x - position.x, d.y - position.y) < d.reach) || items.some(f => f !== bed && inside(f, position, .22));
      return blocked ? [] : [{ id: bed.id + side, position, rotation: bed.rotation }];
    });
  });
}
/** Where a room's ceiling lamp hangs: over the dining table if there is one, else mid-room. */
export function lampSpot(plan: FloorPlan, roomId: string): Point2D | null {
  const room = plan.rooms.find(r => r.id === roomId);
  if (!room) return null;
  const table = (plan.furniture ?? []).find(f => f.kind === 'table' && f.height > .6 && f.width >= 1.2 && pointInPolygon(f.position, room.boundary));
  if (table) return table.position;
  const { width, length } = polygonBounds(room.boundary), middle = { x: Math.min(...room.boundary.map(p => p.x)) + width / 2, y: Math.min(...room.boundary.map(p => p.y)) + length / 2 };
  return pointInPolygon(middle, room.boundary) ? middle : roomInteriorPoint(room.boundary);
}
