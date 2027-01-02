import type { FloorPlan, Furniture, FurnitureKind, Point2D, Room } from '../types/floorPlan';
import { pointInPolygon, polygonArea, polygonBounds, roomInteriorPoint } from './geometry2d';
export const FURNITURE_CATALOG:Record<FurnitureKind,{width:number;depth:number;height:number;color:string}> = {
  bed:{width:1.6,depth:2.1,height:.55,color:'#8c9a86'},sofa:{width:2.2,depth:.9,height:.85,color:'#cfc6b7'},
  table:{width:1.1,depth:.6,height:.42,color:'#c29a6b'},chair:{width:.55,depth:.6,height:.82,color:'#d8cfbf'},
  cabinet:{width:1.7,depth:.6,height:.92,color:'#5f6f63'},wardrobe:{width:1.7,depth:.6,height:2.2,color:'#c3a075'},
  toilet:{width:.5,depth:.7,height:.8,color:'#f6f5f1'},basin:{width:.7,depth:.5,height:.9,color:'#8a5f49'},
  plant:{width:.5,depth:.5,height:1.15,color:'#5f8a50'},car:{width:1.8,depth:4.2,height:1.4,color:'#38506b'}
};
function corners(item:Furniture) {
  const r=item.rotation*Math.PI/180,c=Math.cos(r),s=Math.sin(r);
  return [-1,1].flatMap(x=>[-1,1].map(y=>({x:item.position.x+x*item.width/2*c-y*item.depth/2*s,y:item.position.y+x*item.width/2*s+y*item.depth/2*c})));
}
export function furnitureFits(item:Furniture,room:Room) {
  return [...corners(item),item.position].every(p=>pointInPolygon(p,room.boundary));
}
function overlaps(a:Furniture,b:Furniture) {
  // Conservative circle broadphase followed by axis-aligned footprint bounds.
  const aa=corners(a),bb=corners(b);
  return Math.max(...aa.map(p=>p.x))>Math.min(...bb.map(p=>p.x))-.1 &&
    Math.min(...aa.map(p=>p.x))<Math.max(...bb.map(p=>p.x))+.1 &&
    Math.max(...aa.map(p=>p.y))>Math.min(...bb.map(p=>p.y))-.1 &&
    Math.min(...aa.map(p=>p.y))<Math.max(...bb.map(p=>p.y))+.1;
}
/** Keeps the doorway, the swing of its door and a step beyond it free on both sides. */
function nearOpening(item:Furniture,plan:FloorPlan) {
  return plan.doors.some(o=>{
    const w=plan.walls.find(w=>w.id===o.wallId);if(!w)return false;
    const l=Math.hypot(w.end.x-w.start.x,w.end.y-w.start.y)||1,ux=(w.end.x-w.start.x)/l,uy=(w.end.y-w.start.y)/l;
    const points=corners(item).map(p=>({along:(p.x-w.start.x)*ux+(p.y-w.start.y)*uy,out:(p.y-w.start.y)*ux-(p.x-w.start.x)*uy}));
    const reach=Math.max(.8,o.width),along=points.map(p=>p.along),out=points.map(p=>p.out);
    return Math.max(...along)>o.offset-.08&&Math.min(...along)<o.offset+o.width+.08&&Math.max(...out)>-reach&&Math.min(...out)<reach;
  });
}
function nearStair(item:Furniture,plan:FloorPlan){return plan.stairs.some(s=>{const xs=s.boundary.map(p=>p.x),ys=s.boundary.map(p=>p.y);const c=corners(item);return Math.max(...c.map(p=>p.x))>Math.min(...xs)&&Math.min(...c.map(p=>p.x))<Math.max(...xs)&&Math.max(...c.map(p=>p.y))>Math.min(...ys)&&Math.min(...c.map(p=>p.y))<Math.max(...ys);});}
export function makeFurniture(kind:FurnitureKind,position:Point2D,roomId?:string):Furniture {
  return {id:crypto.randomUUID(),name:kind[0].toUpperCase()+kind.slice(1),kind,position,roomId,rotation:0,...FURNITURE_CATALOG[kind],source:'manual'};
}
type Size={width:number;depth:number;height:number};
interface Spot {position:Point2D;rotation:number;inward:Point2D;centred:number}
/** Places along the room's walls where a piece stands with its back to the wall. */
function wallSpots(plan:FloorPlan,room:Room,size:Size):Spot[] {
  const spots:Spot[]=[],b=room.boundary;
  for(let i=0;i<b.length;i++) {
    const p=b[i],q=b[(i+1)%b.length],length=Math.hypot(q.x-p.x,q.y-p.y);
    if(length<size.width+.06)continue;
    const along={x:(q.x-p.x)/length,y:(q.y-p.y)/length},middle={x:(p.x+q.x)/2,y:(p.y+q.y)/2};
    let inward={x:-along.y,y:along.x};
    if(!pointInPolygon({x:middle.x+inward.x*.05,y:middle.y+inward.y*.05},b))inward={x:-inward.x,y:-inward.y};
    // Boundaries may follow the wall's face or its centre line; stand clear of either.
    const gap=.03+Math.max(0,...plan.walls.map(w=>{
      const l=Math.hypot(w.end.x-w.start.x,w.end.y-w.start.y)||1,ux=(w.end.x-w.start.x)/l,uy=(w.end.y-w.start.y)/l;
      const t=(middle.x-w.start.x)*ux+(middle.y-w.start.y)*uy;
      if(Math.abs(ux*along.y-uy*along.x)>.05||t<-.05||t>l+.05)return 0;
      return w.thickness/2-Math.abs((middle.x-w.start.x)*uy-(middle.y-w.start.y)*ux);
    }));
    const rotation=Math.round(Math.atan2(-inward.x,inward.y)*1800/Math.PI)/10,edge=size.width/2+.1,free=length-edge*2,steps=Math.max(0,Math.round(free/.15));
    for(let k=0;k<=steps;k++) {
      const t=free<=0?length/2:edge+(steps?free*k/steps:free/2),out=gap+size.depth/2;
      spots.push({position:{x:p.x+along.x*t+inward.x*out,y:p.y+along.y*t+inward.y*out},rotation,inward,centred:1-Math.abs(t/length-.5)*2});
    }
  }
  return spots;
}
/** Furnishes rooms the way people do: large pieces against walls, clear of doors, chairs at tables. */
export function stagePlan(plan:FloorPlan,replace=false):FloorPlan {
  const furniture:Furniture[]=replace?[]:[...(plan.furniture??[])];
  for(const room of plan.rooms) {
    if(!replace&&furniture.some(f=>f.roomId===room.id))continue;
    const name=room.name.toLowerCase(),area=polygonArea(room.boundary),centre=roomInteriorPoint(room.boundary);
    const make=(kind:FurnitureKind,position:Point2D,rotation:number,size?:Partial<Size>):Furniture=>({id:crypto.randomUUID(),kind,name:`${room.name} · ${kind}`,roomId:room.id,position,rotation,...FURNITURE_CATALOG[kind],...size,source:'proposed'});
    const free=(item:Furniture)=>furnitureFits(item,room)&&!furniture.some(f=>overlaps(item,f))&&!nearOpening(item,plan)&&!nearStair(item,plan);
    const put=(item:Furniture)=>{if(!free(item))return null;furniture.push(item);return item;};
    const windowDistance=(p:Point2D)=>Math.min(9,...plan.windows.map(o=>{const w=plan.walls.find(w=>w.id===o.wallId);if(!w)return 9;const l=Math.hypot(w.end.x-w.start.x,w.end.y-w.start.y)||1,t=(o.offset+o.width/2)/l;return Math.hypot(p.x-w.start.x-(w.end.x-w.start.x)*t,p.y-w.start.y-(w.end.y-w.start.y)*t);}));
    /** The best free place along a wall; `score` ranks them. */
    const against=(kind:FurnitureKind,score:(s:Spot)=>number,sizes:Partial<Size>[]=[{}])=>{
      for(const size of sizes) {
        const spots=wallSpots(plan,room,{...FURNITURE_CATALOG[kind],...size}).map(s=>({s,item:make(kind,s.position,s.rotation,size)})).filter(o=>free(o.item)).sort((a,b)=>score(b.s)-score(a.s));
        if(spots[0]){furniture.push(spots[0].item);return {...spots[0].s,item:spots[0].item};}
      }
      return null;
    };
    const far=(p:Point2D)=>Math.hypot(p.x-centre.x,p.y-centre.y),from=(p:Point2D,q:Point2D)=>Math.hypot(p.x-q.x,p.y-q.y);
    const corner=(kind:FurnitureKind)=>against(kind,s=>far(s.position));
    const diningSet=()=>{
      const {width,length}=polygonBounds(room.boundary),long=length>width?90:0;
      for(const size of [{width:1.6,depth:.85,height:.75},{width:1.2,depth:.75,height:.75}])for(const rotation of [long,90-long]) {
        // Away from the sofa and its table when they share the room, else in the middle.
        const others=furniture.filter(f=>f.roomId===room.id),x0=Math.min(...room.boundary.map(p=>p.x)),y0=Math.min(...room.boundary.map(p=>p.y));
        let position:Point2D|null=null,best=-Infinity;
        for(let x=x0+.8;x<x0+width-.7;x+=.3)for(let y=y0+.8;y<y0+length-.7;y+=.3) {
          const p={x,y},space=Math.min(2.6,...others.map(f=>Math.hypot(f.position.x-x,f.position.y-y)-f.width/2))-.25*Math.hypot(centre.x-x,centre.y-y);
          if(space>best&&free(make('table',p,rotation,{...size,width:size.width+.5,depth:size.depth+1.5}))){best=space;position=p;}
        }
        if(!position)continue;
        furniture.push(make('table',position,rotation,size));
        const r=rotation*Math.PI/180;
        for(const side of [-1,1])for(const x of [-1,1]) {
          const u=x*size.width*.24,v=side*(size.depth/2+.38);
          // Seats face the table; they tuck slightly under it, so only the room is checked.
          const seat=make('chair',{x:position.x+u*Math.cos(r)-v*Math.sin(r),y:position.y+u*Math.sin(r)+v*Math.cos(r)},rotation+(side>0?180:0),{width:.48,depth:.52});
          if(furnitureFits(seat,room))furniture.push(seat);
        }
        return true;
      }
      return false;
    };
    if(/wardrobe|closet|dressing/.test(name))against('wardrobe',s=>s.centred,[{},{width:1.2}]);
    else if(/bath|toilet|wc|powder|wash/.test(name)){const t=against('toilet',s=>far(s.position),[{width:.42,depth:.68}]);against('basin',s=>s.centred-(t&&from(s.position,t.position)<.9?1:0)+windowDistance(s.position)*.2,[{},{width:.5,depth:.42}]);}
    else if(/bed|suite|nursery/.test(name)) {
      const b=against('bed',s=>s.centred*2+Math.min(1,windowDistance(s.position)*.4),[{width:area>13?1.8:1.6},{width:1.4},{width:1}]);
      against('wardrobe',s=>Math.min(2,windowDistance(s.position))+(b?from(s.position,b.position)*.3:0),[{width:1.8},{width:1.2},{width:.9}]);
      if(area>17)corner('plant');
    }
    else if(/kitchen/.test(name)){against('cabinet',s=>s.centred+(windowDistance(s.position)<1?.6:0),[{width:3},{width:2.4},{width:1.8},{width:1.2}]);if(area>13)diningSet();}
    else if(/laundry|utility|pantry/.test(name))against('cabinet',s=>s.centred,[{},{width:1.2}]);
    else if(/porch|garage|parking/.test(name)){const {width,length}=polygonBounds(room.boundary);if(!put(make('car',centre,length>=width?0:90)))put(make('car',centre,length>=width?90:0));}
    else if(/dining/.test(name)&&!/living/.test(name)){diningSet();corner('plant');}
    else if(/living|lounge|drawing|family|sitting|tv/.test(name)) {
      const s=against('sofa',o=>o.centred*2+Math.min(1,windowDistance(o.position)*.4),[{width:area>16?2.4:2.1},{width:1.7}]);
      if(s) {
        const side={x:-s.inward.y,y:s.inward.x},at=(out:number,across:number)=>({x:s.position.x+s.inward.x*out+side.x*across,y:s.position.y+s.inward.y*out+side.y*across});
        put(make('table',at(1.12,0),s.rotation));
        for(const k of [1,-1])if(put(make('chair',at(1.25,k*1.5),s.rotation+(k>0?90:-90),{width:.8,depth:.86,height:.95})))break;
      }
      if(/dining/.test(name)||area>26)diningSet();
      corner('plant');
    }
    else if(/study|office|library|work/.test(name)) {
      const desk=against('table',s=>s.centred+(windowDistance(s.position)<1.2?.5:0),[{width:1.4,depth:.65,height:.75},{width:1.1,depth:.6,height:.75}]);
      if(desk){const seat=make('chair',{x:desk.position.x+desk.inward.x*.52,y:desk.position.y+desk.inward.y*.52},desk.rotation+180,{width:.5,depth:.54});if(furnitureFits(seat,room))furniture.push(seat);}
      corner('plant');
    }
    else if(/lobby|foyer|entrance|reception/.test(name))corner('plant');
  }
  return {...plan,furniture,metadata:{...plan.metadata,stagingApplied:true}};
}
export function proposeWindows(plan:FloorPlan):FloorPlan {
  if(plan.windows.length)return plan;
  const windows=plan.walls.filter(w=>w.type==='exterior').flatMap(w=>{
    const l=Math.hypot(w.end.x-w.start.x,w.end.y-w.start.y);
    if(l<2.2)return [];
    const rooms=plan.rooms.filter(r=>!r.outdoor&&r.boundary.some(p=>{
      const dx=w.end.x-w.start.x,dy=w.end.y-w.start.y,t=Math.max(0,Math.min(1,((p.x-w.start.x)*dx+(p.y-w.start.y)*dy)/(l*l)));
      return Math.hypot(p.x-(w.start.x+t*dx),p.y-(w.start.y+t*dy))<.6;
    }));
    if(!rooms.length)return [];
    const width=/bath/.test(rooms[0].name.toLowerCase())?.65:1.25;
    const offset=(l-width)/2;
    if(plan.doors.some(o=>o.wallId===w.id&&Math.max(offset,o.offset)<Math.min(offset+width,o.offset+o.width)))return [];
    return [{id:crypto.randomUUID(),wallId:w.id,offset,width,height:1.15,sillHeight:.95,color:'#b9d5de',frameColor:'#627271',source:'proposed' as const,confidence:0}];
  });
  return {...plan,windows};
}

/** Stage fresh server drafts once, and preserve deliberate object deletions. */
export function prepareForViewer(plan:FloorPlan):FloorPlan {
  if(plan.metadata.stagingApplied)return plan;
  return plan.furniture===undefined||plan.metadata.analysisEngine==='cv-ocr'?stagePlan(proposeWindows(plan)):plan;
}
