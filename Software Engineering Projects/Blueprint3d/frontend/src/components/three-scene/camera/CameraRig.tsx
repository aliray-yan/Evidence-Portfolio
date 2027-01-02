import { useLayoutEffect,useRef } from 'react';
import { useFrame,useThree } from '@react-three/fiber';
import type { FloorPlan,Room } from '../../../types/floorPlan';
import { EYE_HEIGHT } from '../geometry';
import { overviewPlacement, roomView } from './placement';
import { roomInteriorPoint } from '../../../utils/geometry2d';
export function CameraRig({plan,mode,room,touring}:{plan:FloorPlan;mode:string;room:Room|null;touring:boolean}) {
  const {camera,size}=useThree(),angle=useRef(0),width=plan.plot.width,length=plan.plot.length,boundary=room?.boundary;
  useLayoutEffect(()=>{
    angle.current=-Math.PI/4;const c:[number,number,number]=[width/2,1.2,length/2];
    const view=room&&mode==='room'?roomView(plan,room):null,p=view??(boundary?roomInteriorPoint(boundary):{x:c[0],y:c[2]});if(view)angle.current=Math.atan2(view.dx,-view.dy);
    if('fov' in camera) {
      // Three.js cameras are mutable scene objects.
      // oxlint-disable-next-line react/immutability
      camera.fov=(mode==='overview'||mode==='plan')?45:mode==='robot'?58:70;
    }
    if(mode==='robot'){camera.up.set(0,1,0);camera.updateProjectionMatrix();return;} // the robot places its own camera
    if(mode==='overview'||mode==='plan'){const aspect=size.width/Math.max(1,size.height),tan=Math.tan(Math.PI/8);camera.up.set(0,1,0);if(mode==='plan'){const topDistance=Math.max(length,width/aspect)/(2*tan)*1.1;camera.up.set(0,0,-1);camera.position.set(c[0],topDistance,c[2]+.001);camera.lookAt(c[0],0,c[2]);}else{const view=overviewPlacement(plan,aspect);camera.position.set(...view.position);camera.lookAt(...view.target);}}
    else {camera.up.set(0,1,0);camera.position.set(p.x,EYE_HEIGHT,p.y);camera.lookAt(p.x+(view?.dx??-.7),EYE_HEIGHT-.22,p.y+(view?.dy??-.7));}
    camera.updateProjectionMatrix();
    // The plan is read for its plot only; editing the plan must not move the camera.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  },[camera,width,length,mode,boundary,size.width,size.height]);
  useFrame((_,delta)=>{if(touring&&boundary){angle.current+=Math.min(delta,.05)*.22;const p=camera.position;camera.lookAt(p.x+Math.sin(angle.current),EYE_HEIGHT-.25,p.z-Math.cos(angle.current));}});
  return null;
}
