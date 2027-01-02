import { useMemo } from 'react';
import type { FloorPlan, Point2D } from '../../types/floorPlan';
import { pointInPolygon, polygonArea } from '../../utils/geometry2d';
import { curtain, nightstand, rug } from './furnitureModels';
import { wallLength } from './geometry';
import { lampSpot, local, nightstandSpots } from './decorLayout';
import { Assembly, rod } from './shapes';
import { brass } from './library';
import { Parts, ScannedModel } from './FurnitureMesh';
/** Finishing touches that follow the furniture: they are drawn, never saved to the plan. */
function Curtain({ width, drop, color }: { width: number; drop: number; color: string }) {
  const cloth = useMemo(() => curtain(width, drop, color), [width, drop, color]);
  return <mesh geometry={cloth.geometry} material={cloth.material} position={[0, cloth.offset, 0]} castShadow/>;
}
function Rail({ length }: { length: number }) {
  const parts = useMemo(() => new Assembly().add(brass(), rod(.011, length, .011, 12), [0, 0, 0], [0, 0, Math.PI / 2]).parts(), [length]);
  return <Parts parts={parts}/>;
}
function Rug({ width, depth, color }: { width: number; depth: number; color: string }) { const parts = useMemo(() => rug(width, depth, color), [width, depth, color]); return <Parts parts={parts}/>; }
function Nightstand() { const parts = useMemo(() => nightstand(), []); return <Parts parts={parts}/>; }
export function Decor({ plan, full }: { plan: FloorPlan; full: boolean }) {
  const items = plan.furniture ?? [];
  const at = (p: Point2D, rotation = 0) => ({ position: [p.x, 0, p.y] as [number, number, number], rotation: [0, -rotation * Math.PI / 180, 0] as [number, number, number] });
  return <>{items.map(item => {
    const room = plan.rooms.find(r => pointInPolygon(item.position, r.boundary));
    if (!room) return null;
    /** The largest rug that stays on this floor and out of doorways. */
    const rugFor = (sizes: [number, number][], centre: Point2D) => sizes.find(([w, d]) => [-1, 1].every(x => [-1, 1].every(z => pointInPolygon(local({ ...item, position: centre }, x * w / 2, z * d / 2), room.boundary))));
    if (item.kind === 'bed') {
      const centre = local(item, 0, item.depth * .16), size = rugFor([[item.width + 1.3, 1.9], [item.width + .8, 1.7], [item.width + .4, 1.5]], centre);
      return size && <group key={item.id} {...at(centre, item.rotation)}><Rug width={size[0]} depth={size[1]} color="#e6dfd2"/></group>;
    }
    if (item.kind === 'sofa') {
      const centre = local(item, 0, item.depth / 2 + .62), size = rugFor([[item.width + .7, 2.1], [item.width + .2, 1.8], [item.width - .2, 1.5]], centre);
      return size && <group key={item.id} {...at(centre, item.rotation)}><Rug width={size[0]} depth={size[1]} color="#ded5c4"/></group>;
    }
    if (item.kind === 'table' && item.height < .55) return <group key={item.id} {...at(item.position, item.rotation)}><group position={[item.width * .2, item.height, 0]}><ScannedModel name="vase" size={[.15, .28, .15]} even/></group></group>;
    return null;
  })}
  {nightstandSpots(plan).map(n => <group key={n.id} {...at(n.position, n.rotation)}><Nightstand/></group>)}
  {full && plan.rooms.filter(r => !r.outdoor && polygonArea(r.boundary) > 7 && !/bath|stair|toilet|wc/i.test(r.name)).map(room => {
    const p = lampSpot(plan, room.id), ceiling = room.ceilingHeight ?? 2.8;
    return p && <group key={'lamp-' + room.id} position={[p.x, ceiling - .8, p.y]}><ScannedModel name="pendant" size={[.4, .8, .4]} even/></group>;
  })}
  {full && plan.windows.map(o => {
    const wall = plan.walls.find(w => w.id === o.wallId);
    if (!wall) return null;
    const l = wallLength(wall), ux = (wall.end.x - wall.start.x) / l, uy = (wall.end.y - wall.start.y) / l, t = o.offset + o.width / 2, p = { x: wall.start.x + ux * t, y: wall.start.y + uy * t };
    const top = Math.min(wall.height - .06, (o.sillHeight ?? 0) + o.height + .16), out = wall.thickness / 2 + .07;
    return [-1, 1].map(s => {
      const q = { x: p.x - uy * s * (wall.thickness / 2 + .4), y: p.y + ux * s * (wall.thickness / 2 + .4) }, room = plan.rooms.find(r => !r.outdoor && pointInPolygon(q, r.boundary));
      if (!room || !/bed|living|lounge|drawing|dining|family|sitting|study|office|suite/i.test(room.name) || t - o.width / 2 < .35 || l - t - o.width / 2 < .35) return null;
      return <group key={o.id + s} position={[p.x - uy * s * out, top, p.y + ux * s * out]} rotation={[0, -Math.atan2(uy, ux), 0]}><Rail length={o.width + .75}/>{[-1, 1].map(k => <group key={k} position={[k * (o.width / 2 + .14), -.01, 0]}><Curtain width={.4} drop={top - .02} color="#efe9de"/></group>)}</group>;
    });
  })}
  {full && items.filter(i => i.kind === 'sofa').map(item => {
    // A picture above the sofa, unless a window is there.
    const wallPoint = local(item, 0, -item.depth / 2), clear = plan.windows.concat(plan.doors).every(o => { const w = plan.walls.find(w => w.id === o.wallId); if (!w) return true; const t = (o.offset + o.width / 2) / wallLength(w); return Math.hypot(w.start.x + (w.end.x - w.start.x) * t - wallPoint.x, w.start.y + (w.end.y - w.start.y) * t - wallPoint.y) > o.width / 2 + .7; });
    return clear && onWall(plan, wallPoint) && <group key={'picture-' + item.id} {...at(wallPoint, item.rotation)}><group position={[0, 1.4, -.005]}><ScannedModel name="picture" size={[1.05, .7, .035]}/></group></group>;
  })}</>;
}
const onWall = (plan: FloorPlan, p: Point2D) => plan.walls.some(w => { const l = wallLength(w), ux = (w.end.x - w.start.x) / l, uy = (w.end.y - w.start.y) / l, t = (p.x - w.start.x) * ux + (p.y - w.start.y) * uy; return t > .5 && t < l - .5 && Math.abs((p.x - w.start.x) * uy - (p.y - w.start.y) * ux) < w.thickness / 2 + .09; });
