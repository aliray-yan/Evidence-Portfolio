import { useEffect,useMemo } from 'react';
import * as THREE from 'three';
import { Html,Edges } from '@react-three/drei';
import type { FloorPlan, Point2D, Room, Wall } from '../../types/floorPlan';
import type { Selection } from '../floor-plan-2d/types';
import type { FloorPlanAction } from '../floor-plan-2d/floorPlanReducer';
import { RoomMesh } from './RoomMesh';
import { WallMesh } from './WallMesh';
import { FurnitureMesh } from './FurnitureMesh';
import { StairMesh } from './StairMesh';
import { Decor } from './Decor';
import { plain, surface } from './library';
import { enclosedStrips, sheet, step } from './enclosure';
import { metricUV } from './shapes';
import { polygonCentroid } from '../../utils/geometry2d';
function Slab({width,length}:{width:number;length:number}) {
  const geometry=useMemo(()=>metricUV(new THREE.BoxGeometry(width,.16,length)),[width,length]);
  useEffect(()=>()=>geometry.dispose(),[geometry]);
  return <primitive attach="geometry" object={geometry}/>;
}
/** Floor and roof for all the walls enclose, just behind the floors and ceilings of the rooms themselves. */
function Enclosure({plan,height,roof}:{plan:FloorPlan;height:number;roof:boolean}) {
  const {plot,walls,rooms}=plan;
  const {floor,top,under,steps,low}=useMemo(()=>{
    const indoor=rooms.filter(r=>!r.outdoor),level=(r:Room)=>r.ceilingHeight??height,low=indoor.length?Math.min(...indoor.map(level)):height,tall=indoor.filter(r=>level(r)>low+.01);
    const all=enclosedStrips({plot,walls,rooms}),strips=tall.length?enclosedStrips({plot,walls,rooms},tall):all;
    return {low,floor:sheet(all,true),top:sheet(strips,true),under:sheet(strips,false),steps:tall.map(r=>step(r.boundary,low,level(r)+.03))};
  },[plot,walls,rooms,height]);
  useEffect(()=>()=>{for(const g of [floor,top,under,...steps])g.dispose();},[floor,top,under,steps]);
  return <><mesh geometry={floor} position={[0,-.006,0]} material={surface('floor-oak',undefined,{roughness:.72})} receiveShadow/>
    {roof&&<><mesh geometry={top} position={[0,low+.03,0]} material={plain('#d8d3c8',.95)} castShadow receiveShadow/><mesh geometry={under} position={[0,low+.004,0]} material={plain('#f8f6f1',.95)} receiveShadow/>
      {steps.map((g,i)=><mesh key={i} geometry={g} material={surface('plaster','#f6f3ec',{roughness:1,map:null})} castShadow receiveShadow/>)}</>}</>;
}
/** Whether another wall meets the end of this one at an angle, so the corner between them needs filling. */
function turnsAt(plan:FloorPlan,wall:Wall,end:Point2D) {
  const dx=wall.end.x-wall.start.x,dy=wall.end.y-wall.start.y;
  return plan.walls.some(o=>o.id!==wall.id&&[o.start,o.end].some(p=>Math.hypot(p.x-end.x,p.y-end.y)<.06)&&Math.abs(dx*(o.end.y-o.start.y)-dy*(o.end.x-o.start.x))>.3*Math.hypot(dx,dy)*Math.hypot(o.end.x-o.start.x,o.end.y-o.start.y));
}
/** Grass around the house. Seen from above it fades out like a model's base; from inside it runs to the horizon. */
function Lawn({width,length,wide}:{width:number;length:number;wide:boolean}) {
  const radius=wide?90:Math.hypot(width,length)/2+Math.max(width,length)*.42;
  const geometry=useMemo(()=>{const g=new THREE.CircleGeometry(radius,96),uv=g.attributes.uv,p=g.attributes.position;for(let i=0;i<uv.count;i++)uv.setXY(i,p.getX(i),p.getY(i));return g;},[radius]);
  const material=useMemo(()=>{
    const m=(surface('grass',undefined,{roughness:1}) as THREE.MeshStandardMaterial).clone();
    m.transparent=true;
    m.onBeforeCompile=shader=>{
      shader.uniforms.reach={value:radius};
      shader.vertexShader=shader.vertexShader.replace('#include <common>','#include <common>\nvarying vec2 vGround;').replace('#include <begin_vertex>','#include <begin_vertex>\nvGround=position.xy;');
      shader.fragmentShader=shader.fragmentShader.replace('#include <common>','#include <common>\nvarying vec2 vGround;uniform float reach;')
        // A second, larger repeat hides the tiling.
        .replace('#include <map_fragment>','#include <map_fragment>\ndiffuseColor.rgb*=.55+1.5*texture2D(map,vMapUv*.137).g;')
        .replace('#include <opaque_fragment>','diffuseColor.a*=1.-smoothstep(reach*.62,reach,length(vGround));\n#include <opaque_fragment>');
    };
    return m;
  },[radius]);
  useEffect(()=>()=>{geometry.dispose();material.dispose();},[geometry,material]);
  return <mesh geometry={geometry} material={material} position={[width/2,-.12,length/2]} rotation={[-Math.PI/2,0,0]} receiveShadow renderOrder={-1}/>;
}
export function FloorPlanScene({floorPlan,cutaway=false,furnished=true,labels=false,selection,onSelect,onEdit,gizmo='translate'}:{floorPlan:FloorPlan;cutaway?:boolean;furnished?:boolean;labels?:boolean;selection?:Selection|null;onSelect?:(s:Selection)=>void;onEdit?:(a:FloorPlanAction)=>void;gizmo?:'translate'|'rotate'}) {
  const w=floorPlan.plot.width,l=floorPlan.plot.length,height=Math.max(2.8,...floorPlan.walls.map(w=>w.height));
  return <>
    <mesh position={[w/2,-.09,l/2]} material={surface('paving',undefined,{roughness:1})} receiveShadow><Slab width={w+1.6} length={l+1.6}/></mesh>
    <Lawn width={w} length={l} wide={!cutaway}/>
    <Enclosure plan={floorPlan} height={height} roof={!cutaway}/>
    {floorPlan.rooms.map(r=><RoomMesh key={r.id} room={r} showCeiling={!cutaway} ceilingHeight={height} selected={selection?.type==='room'&&selection.id===r.id} onSelect={onSelect?()=>onSelect({type:'room',id:r.id}):undefined}/>)}
    {floorPlan.walls.map(w=>{const h=cutaway?Math.min(w.height,1.35):w.height;return <WallMesh key={w.id} corners={[turnsAt(floorPlan,w,w.start),turnsAt(floorPlan,w,w.end)]} full={!cutaway} wall={{...w,height:h}} doors={floorPlan.doors.filter(o=>o.wallId===w.id).map(o=>cutaway?{...o,height:Math.min(o.height,h)}:o)} windows={floorPlan.windows.filter(o=>o.wallId===w.id).map(o=>{if(!cutaway)return o;const sill=Math.min(o.sillHeight??0,h*.5);return {...o,sillHeight:sill,height:Math.min(o.height,h-sill)};})} selection={selection} onSelect={onSelect}/>;})}
    {floorPlan.columns.map(c=><mesh key={c.id} position={[c.position.x,(cutaway?Math.min(c.height,1.1):c.height)/2,c.position.y]} castShadow onClick={e=>{if(onSelect){e.stopPropagation();onSelect({type:'column',id:c.id});}}}><boxGeometry args={[c.width,cutaway?Math.min(c.height,1.1):c.height,c.depth]}/><meshStandardMaterial color={c.color??'#d3ccbd'}/>{selection?.type==='column'&&selection.id===c.id&&<Edges color="#dba14c"/>}</mesh>)}
    {floorPlan.stairs.map(s=><StairMesh key={s.id} stair={s} selected={selection?.type==='stair'&&selection.id===s.id} onSelect={onSelect?()=>onSelect({type:'stair',id:s.id}):undefined}/>)}
    {furnished&&(floorPlan.furniture??[]).map(item=><FurnitureMesh key={item.id} item={item} full={!cutaway} selected={selection?.type==='furniture'&&selection.id===item.id} onSelect={onSelect?()=>onSelect({type:'furniture',id:item.id}):undefined} editable={!!onEdit} gizmo={gizmo} onChange={onEdit?changes=>onEdit({type:'UPDATE_FURNITURE',id:item.id,changes}):undefined}/>)}
    {furnished&&<Decor plan={floorPlan} full={!cutaway}/>}
    {labels&&floorPlan.rooms.map(r=>{const p=polygonCentroid(r.boundary);return <Html key={r.id} position={[p.x,.08,p.y]} center zIndexRange={[10,0]} style={{pointerEvents:'none'}}><div className="scene-room-label">{r.name}</div></Html>;})}
  </>;
}
