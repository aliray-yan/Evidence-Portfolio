import { useEffect, useMemo } from 'react';
import { BufferAttribute, ShapeGeometry } from 'three';
import { roomShape } from './geometry';
import { plain, surface } from './library';
import type { Point2D, Room } from '../../types/floorPlan';
function floorMaterial(finish: string, color: string | undefined, outdoor: boolean) {
  if (finish === 'tile') return surface('tile', color ?? '#f3efe7', { roughness: .55 });
  if (finish === 'stone') return surface('stone', color, { roughness: .8 });
  if (finish === 'concrete' || outdoor) return surface('paving', color, { roughness: 1 });
  if (finish === 'carpet') return surface('wool', color ?? '#d9d1c3', { roughness: 1 });
  if (finish === 'walnut') return surface('floor-oak', color ?? '#a5785a', { roughness: .7 });
  return surface('floor-oak', color, { roughness: .72 });
}
/** The room's outline laid flat, facing up for floors and roofs or down for ceilings. UVs are in metres. */
function flat(boundary: Point2D[], up: boolean) {
  const shape = new ShapeGeometry(roomShape(boundary)), p = shape.attributes.position, uv = shape.attributes.uv;
  const xs = boundary.map(q => q.x), ys = boundary.map(q => q.y), long = Math.max(...ys) - Math.min(...ys) > Math.max(...xs) - Math.min(...xs);
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i);
    p.setXYZ(i, x, 0, y);
    // Boards run along the longer side of the room.
    uv.setXY(i, long ? x : y, long ? y : x);
  }
  if (up) {
    const index = [...shape.index!.array];
    for (let i = 0; i < index.length; i += 3) [index[i], index[i + 1]] = [index[i + 1], index[i]];
    shape.setIndex(new BufferAttribute(new Uint16Array(index), 1));
  }
  shape.computeVertexNormals();
  return shape;
}
export function RoomMesh({room,showCeiling=true,ceilingHeight=2.8,selected=false,onSelect}:{room:Room;showCeiling?:boolean;ceilingHeight?:number;selected?:boolean;onSelect?:()=>void}) {
  const up=useMemo(()=>flat(room.boundary,true),[room.boundary]),down=useMemo(()=>flat(room.boundary,false),[room.boundary]),height=room.ceilingHeight??ceilingHeight;
  useEffect(()=>()=>{up.dispose();down.dispose();},[up,down]);
  const click=(e:{stopPropagation:()=>void})=>{if(onSelect){e.stopPropagation();onSelect();}};
  return <group><mesh name="floor" geometry={up} material={floorMaterial(room.floorMaterialKey??'wood',room.floorColor,!!room.outdoor)} receiveShadow onClick={click}/>
    {selected&&<mesh geometry={up} position={[0,.014,0]}><meshBasicMaterial color="#d5ac4c" transparent opacity={.16} depthWrite={false}/></mesh>}
    {showCeiling&&!room.outdoor&&<mesh name="ceiling" geometry={down} material={plain(room.ceilingColor??'#f8f6f1',.95)} position={[0,height,0]} receiveShadow onClick={click}/>}
    {showCeiling&&!room.outdoor&&<mesh geometry={up} position={[0,height+.03,0]} material={plain('#d8d3c8',.95)} castShadow receiveShadow/>}
  </group>;
}
