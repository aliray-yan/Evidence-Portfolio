import { useEffect, useMemo } from 'react';
import { Edges } from '@react-three/drei';
import { computeWallSegments, segmentTransform, wallLength, type OpeningSpan } from './geometry';
import { getMaterial } from './materials';
import type { Opening, Wall } from '../../types/floorPlan';
import type { Selection } from '../floor-plan-2d/types';
import { brass, glass, oak, plain, surface } from './library';
import { Assembly, box, rod, soft, type Part } from './shapes';
import { Parts } from './FurnitureMesh';
/** Colours the first version of the app gave every door and window frame. */
const EARLIER_FRAMES = ['#b9aa95', '#64716c', '#627271', '#887f6d', '#62716b'];
const FRAME = '#f1eee7', WINDOW_FRAME = '#3a3f3f';
const frameColor = (color: string | undefined, standard: string) => !color || EARLIER_FRAMES.includes(color) ? standard : color;
function useParts(build: () => Part[], deps: unknown[]) {
  // The builders are pure functions of `deps`.
  // oxlint-disable-next-line react/exhaustive-deps
  return useMemo(build, deps);
}
function Door({ door, thickness, full, selected }: { door: Opening; thickness: number; full: boolean; selected: boolean }) {
  const { width: w, height: h, swing, color } = door, right = swing === 'right', sliding = swing === 'sliding', open = swing === 'none', frame = frameColor(door.frameColor, FRAME);
  const casing = useParts(() => {
    const a = new Assembly(), paint = plain(frame, .5);
    for (const s of [-1, 1]) {
      a.add(paint, box(.035, h, thickness + .02), [s * (w / 2 - .0175), h / 2, 0]);
      for (const f of [-1, 1]) a.add(paint, soft(.07, h + (full ? .07 : 0), .016, .004, 1), [s * (w / 2 + .03), (h + (full ? .07 : 0)) / 2, f * (thickness / 2 + .006)]);
    }
    if (full) {
      a.add(paint, box(w, .035, thickness + .02), [0, h - .0175, 0]);
      for (const f of [-1, 1]) a.add(paint, soft(w + .13, .07, .016, .004, 1), [0, h + .035, f * (thickness / 2 + .006)]);
    }
    return a.parts();
  }, [w, h, thickness, full, frame]);
  const leaf = useParts(() => {
    if (open)
      return [];
    const a = new Assembly(), wood = color && !['#ad835c', '#ad825b'].includes(color) ? plain(color, .5) : oak('#e9d9c4'), wide = w - .075, tall = h - (full ? .045 : .01), x = (right ? -1 : 1) * wide / 2;
    a.add(wood, soft(wide, tall, .042, .003, 1), [x, tall / 2 + .006, 0], [0, 0, 0], 1);
    // Raised panels, two to a door.
    const panels: [number, number][] = full ? [[.2, tall * .42], [tall * .42 + .3, tall - .16]] : [[.2, tall - .15]];
    for (const [from, to] of panels) for (const f of [-1, 1]) if (to - from > .15) {
      const mid = (from + to) / 2;
      a.add(wood, soft(wide - .24, to - from, .012, .005, 2), [x, mid, f * .022], [0, 0, 0], 1);
      a.add(wood, soft(wide - .32, to - from - .08, .012, .005, 2), [x, mid, f * .03], [0, 0, 0], 1);
    }
    const edge = (right ? -1 : 1) * (wide - .06), height = Math.min(1.02, tall - .12);
    for (const f of [-1, 1]) {
      a.add(brass(), rod(.024, .008, .024, 24), [edge, height, f * .025], [Math.PI / 2, 0, 0]).add(brass(), rod(.008, .045, .008, 12), [edge, height, f * .045], [Math.PI / 2, 0, 0]);
      a.add(brass(), soft(.12, .016, .014, .006, 2), [edge - (right ? -1 : 1) * .048, height, f * .066]);
    }
    return a.parts();
  }, [w, h, right, open, full, color]);
  const angle = Math.min(door.openAngle ?? 80, 90);
  return <><Parts parts={casing}/>
    {!open && <group position={[(right ? 1 : -1) * (w / 2 - .037 + (sliding ? w * angle / 90 * .95 : 0)), 0, sliding ? thickness / 2 + .045 : 0]} rotation={[0, sliding ? 0 : (right ? -1 : 1) * (door.openAngle ?? 80) * Math.PI / 180, 0]}><Parts parts={leaf}/></group>}
    {selected && <mesh position={[0, h / 2, 0]}><boxGeometry args={[w + .15, h, thickness + .08]}/><meshBasicMaterial transparent opacity={0} depthWrite={false}/><Edges color="#dba14c"/></mesh>}
  </>;
}
function Window({ window: o, thickness, full, selected }: { window: Opening; thickness: number; full: boolean; selected: boolean }) {
  const { width: w, height: h } = o, frame = frameColor(o.frameColor, WINDOW_FRAME);
  const parts = useParts(() => {
    const a = new Assembly(), metal = plain(frame, .42, .25), panes = Math.max(1, Math.round(w / .75)), cell = w / panes, bar = .045;
    for (const s of [-1, 1]) a.add(metal, box(bar, h, .07), [s * (w / 2 - bar / 2), 0, 0]);
    a.add(metal, box(w, bar, .07), [0, -h / 2 + bar / 2, 0]);
    if (full) a.add(metal, box(w, bar, .07), [0, h / 2 - bar / 2, 0]);
    for (let i = 1; i < panes; i++) a.add(metal, box(bar, h, .06), [-w / 2 + cell * i, 0, 0]);
    // A stone board inside and a sill outside.
    a.add(plain('#efece5', .4), soft(w + .1, .03, thickness + .09, .006, 2), [0, -h / 2 - .012, 0]);
    return a.parts();
  }, [w, h, thickness, full, frame]);
  return <><Parts parts={parts}/><mesh material={glass(['#b9d5de', '#a3c5d4'].includes(o.color ?? '') ? undefined : o.color)}><boxGeometry args={[w - .06, h - .05, .012]}/></mesh>
    {selected && <mesh><boxGeometry args={[w, h, thickness + .06]}/><meshBasicMaterial transparent opacity={0} depthWrite={false}/><Edges color="#dba14c"/></mesh>}</>;
}
/** `full` is false when the wall is cut low to look inside. `corners` marks the ends that fill a corner with another wall. */
export function WallMesh({wall,doors,windows,selection,onSelect,full=true,corners}:{wall:Wall;corners?:[boolean,boolean];doors:Opening[];windows:Opening[];selection?:Selection|null;onSelect?:(s:Selection)=>void;full?:boolean}) {
  const length=wallLength(wall),dx=wall.end.x-wall.start.x,dy=wall.end.y-wall.start.y,key=wall.materialKey??'painted-wall',material=getMaterial(key);
  const segments=useMemo(()=>{
    const spans:OpeningSpan[]=[...doors.map(o=>({offset:o.offset,width:o.width,holeYStart:0,holeYEnd:o.height})),...windows.map(o=>({offset:o.offset,width:o.width,holeYStart:o.sillHeight??0,holeYEnd:(o.sillHeight??0)+o.height}))];
    return computeWallSegments(wall,spans);
  },[wall,doors,windows]);
  const [startsCorner,endsCorner]=corners??[false,false],color=wall.color??(key==='painted-wall'?'#f6f3ec':material.color);
  const parts=useMemo(()=>{
    const a=new Assembly(),plaster=surface('plaster',color,{roughness:1,map:null}),skirting=plain('#faf8f3',.45);
    for(const segment of segments) {
      const {position,dimensions}=segmentTransform(wall,segment),half=wall.thickness/2;
      if(startsCorner&&position[0]-dimensions[0]/2<.001-length/2){position[0]-=half/2;dimensions[0]+=half;}
      if(endsCorner&&position[0]+dimensions[0]/2>length/2-.001){position[0]+=half/2;dimensions[0]+=half;}
      a.add(plaster,box(...dimensions),position);
      if(segment.yStart===0&&segment.yEnd>.3)a.add(skirting,box(dimensions[0],.085,wall.thickness+.022),[position[0],.0425,0]);
    }
    return a.parts();
  },[segments,wall,color,length,startsCorner,endsCorner]);
  useEffect(()=>()=>parts.forEach(p=>p.geometry.dispose()),[parts]);
  const click=(type:Selection['type'],id:string)=>(e:{stopPropagation:()=>void})=>{if(onSelect){e.stopPropagation();onSelect({type,id});}};
  const chosen=(type:Selection['type'],id:string)=>selection?.type===type&&selection.id===id;
  return <group position={[(wall.start.x+wall.end.x)/2,0,(wall.start.y+wall.end.y)/2]} rotation={[0,-Math.atan2(dy,dx),0]}>
    <group onClick={click('wall',wall.id)}><Parts parts={parts}/></group>
    {chosen('wall',wall.id)&&<mesh position={[0,wall.height/2,0]}><boxGeometry args={[length+.02,wall.height+.02,wall.thickness+.03]}/><meshBasicMaterial transparent opacity={0} depthWrite={false}/><Edges color="#dba14c"/></mesh>}
    {doors.map(o=><group key={o.id} position={[o.offset+o.width/2-length/2,0,0]} onClick={click('door',o.id)}><Door door={o} thickness={wall.thickness} full={full} selected={chosen('door',o.id)}/></group>)}
    {windows.map(o=><group key={o.id} position={[o.offset+o.width/2-length/2,(o.sillHeight??0)+o.height/2,0]} onClick={click('window',o.id)}><Window window={o} thickness={wall.thickness} full={full} selected={chosen('window',o.id)}/></group>)}
  </group>;
}
