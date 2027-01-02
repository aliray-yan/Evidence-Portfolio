import { useEffect, useMemo, useRef } from 'react';
import { Edges, TransformControls } from '@react-three/drei';
import * as THREE from 'three';
import type { Furniture } from '../../types/floorPlan';
import { FURNITURE_CATALOG } from '../../utils/staging';
import { getModel, type ModelName } from './library';
import type { Part } from './shapes';
import { buildFurniture, furnitureColor, scannedModel } from './furnitureModels';
export function Parts({ parts }: { parts: Part[] }) {
  useEffect(() => () => parts.forEach(p => p.geometry.dispose()), [parts]);
  return <>{parts.map((p, i) => <mesh key={i} geometry={p.geometry} material={p.material} castShadow receiveShadow/>)}</>;
}
/** A scanned model stood on the floor and scaled to `size` (or evenly, to its height). */
export function ScannedModel({ name, size, even = false, color }: { name: ModelName; size: [number, number, number]; even?: boolean; color?: string }) {
  const [w, h, d] = size;
  const object = useMemo(() => {
    const source = getModel(name);
    if (!source)
      return null;
    const copy = source.clone(true), bounds = new THREE.Box3().setFromObject(copy), real = bounds.getSize(new THREE.Vector3()), centre = bounds.getCenter(new THREE.Vector3());
    copy.position.sub(new THREE.Vector3(centre.x, bounds.min.y, centre.z));
    if (color)
      copy.traverse(o => { if (o instanceof THREE.Mesh) { o.material = (o.material as THREE.MeshStandardMaterial).clone(); o.material.color.set(color); } });
    const holder = new THREE.Group();
    holder.add(copy);
    if (even)
      holder.scale.setScalar(h / real.y);
    else
      holder.scale.set(w / real.x, h / real.y, d / real.z);
    return holder;
  }, [name, w, h, d, even, color]);
  return object && <primitive object={object}/>;
}
export function FurnitureMesh({item,selected,onSelect,onChange,gizmo='translate',editable=false,full=true}:{item:Furniture;selected?:boolean;onSelect?:()=>void;onChange?:(changes:Partial<Furniture>)=>void;gizmo?:'translate'|'rotate';editable?:boolean;full?:boolean}) {
  const group=useRef<THREE.Group>(null);
  const {kind,width:w,depth:d,height:h}=item,color=furnitureColor(kind,item.color),scanned=scannedModel(kind,w,h);
  const model=scanned&&getModel(scanned)?scanned:null;
  const parts=useMemo(()=>model?[]:buildFurniture(kind,w,d,h,color,full),[model,kind,w,d,h,color,full]);
  return <><group ref={group} name={'furniture-'+item.id} position={[item.position.x,item.elevation??0,item.position.y]} rotation={[0,-item.rotation*Math.PI/180,0]} onClick={e=>{if(onSelect){e.stopPropagation();onSelect();}}}>
    {model?<ScannedModel name={model} size={[w,h,d]} even={kind==='plant'} color={color===FURNITURE_CATALOG[kind].color?undefined:color}/>:<Parts parts={parts}/>}
    {selected&&<mesh position={[0,h*.6,0]}><boxGeometry args={[w+.08,h*1.25,d+.08]}/><meshBasicMaterial transparent opacity={0} depthWrite={false}/><Edges color="#dc9b45"/></mesh>}</group>
    {selected&&editable&&onChange&&<TransformControls object={group as React.RefObject<THREE.Group>} mode={gizmo} translationSnap={.05} rotationSnap={Math.PI/36} showX={gizmo==='translate'} showY={gizmo==='rotate'} showZ={gizmo==='translate'} size={.75} onMouseUp={()=>{const object=group.current;if(object)onChange({position:{x:object.position.x,y:object.position.z},rotation:-object.rotation.y*180/Math.PI,elevation:object.position.y});}}/>}
  </>;
}
