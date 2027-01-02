import { useMemo } from 'react';
import { ExtrudeGeometry, Shape } from 'three';
import { Edges } from '@react-three/drei';
import type { Stair } from '../../types/floorPlan';
import { polygonBounds } from '../../utils/geometry2d';
import { oak, plain } from './library';
import { Assembly, box, rod, soft } from './shapes';
import { Parts } from './FurnitureMesh';
const EARLIER = ['#bbaa89', '#baab8b', '#b9ad97', '#c6b598'];
export function StairMesh({stair,selected,onSelect}:{stair:Stair;selected?:boolean;onSelect?:()=>void}) {
  const {width,length}=polygonBounds(stair.boundary),x=Math.min(...stair.boundary.map(p=>p.x)),z=Math.min(...stair.boundary.map(p=>p.y));
  const count=Math.max(3,Math.min(40,stair.steps??16)),height=stair.height??2.8,rise=height/count,curved=stair.shape==='curved',turned=stair.shape==='u-shaped';
  const color=!stair.color||EARLIER.includes(stair.color)?undefined:stair.color;
  const parts=useMemo(()=>{
    const a=new Assembly(),wood=oak(color),body=plain('#f1ede5',.8),rail=plain('#2a2d2f',.45,.5);
    // A painted body with an oak tread on every step.
    const step=(cx:number,cz:number,w:number,d:number,top:number,grain:0|2=0)=>{a.add(body,box(w,top-.035,d),[cx,(top-.035)/2,cz]);a.add(wood,soft(w+.02,.035,d+.025,.008,2),[cx,top-.0175,cz],[0,0,0],grain);};
    if(curved) {
      const radius=width/2,inner=radius*.38;
      for(let i=0;i<count;i++) {
        const from=Math.PI*i/count,to=Math.PI*(i+1)/count,shape=new Shape();
        shape.moveTo(inner*Math.cos(from),inner*Math.sin(from));shape.lineTo(radius*Math.cos(from),radius*Math.sin(from));shape.absarc(0,0,radius,from,to,false);shape.lineTo(inner*Math.cos(to),inner*Math.sin(to));shape.absarc(0,0,inner,to,from,true);
        const slab=(depth:number)=>new ExtrudeGeometry(shape,{depth,bevelEnabled:false,steps:1,curveSegments:6});
        const top=(i+1)*rise;
        a.add(body,slab(Math.min(.16,top-.04)),[0,Math.max(0,top-.2),0],[-Math.PI/2,0,0]);a.add(wood,slab(.04),[0,top-.04,0],[-Math.PI/2,0,0]);
        const middle=(from+to)/2;
        a.add(rail,rod(.009,.9,.009,8),[(radius-.05)*Math.cos(middle),top+.45,-(radius-.05)*Math.sin(middle)]);
        a.add(rail,soft(.045,.03,(radius-.05)*Math.PI/count+.03,.01,2),[(radius-.05)*Math.cos(middle),top+.9,-(radius-.05)*Math.sin(middle)],[0,middle,0]);
      }
    } else if(turned) {
      const first=Math.ceil(count/2),second=count-first,landing=Math.min(width/2,length*.4),run=length-landing,flight=(width-.12)/2;
      step(0,-length/2+landing/2,width,landing,first*rise);
      for(let i=0;i<first;i++)step(-(flight+.12)/2,length/2-(i+.5)*run/first,flight,run/first,(i+1)*rise);
      for(let i=0;i<second;i++)step((flight+.12)/2,-length/2+landing+(i+.5)*run/second,flight,run/second,(first+i+1)*rise);
    } else for(let i=0;i<count;i++)step(0,-length/2+(i+.5)*length/count,width,length/count,(i+1)*rise);
    return a.parts();
  },[curved,turned,width,length,count,rise,color]);
  return <group position={[x+width/2,0,z+(curved?length:length/2)]} rotation={[0,-(stair.rotation??0)*Math.PI/180,0]} onClick={e=>{if(onSelect){e.stopPropagation();onSelect();}}}>
    <Parts parts={parts}/>
    {selected&&<mesh position={[0,height/2,curved?-length/2:0]}><boxGeometry args={[width+.04,height,length+.04]}/><meshBasicMaterial transparent opacity={0} depthWrite={false}/><Edges color="#da9c42"/></mesh>}
  </group>;
}
