import { useEffect, useMemo, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import type { FloorPlan, Point2D, Room } from '../../../types/floorPlan';
import { pointInPolygon } from '../../../utils/geometry2d';
import { KEY_TO_DIRECTION } from '../camera/movement';
import { Parts } from '../FurnitureMesh';
import { brass, glow, plain, blackMetal } from '../library';
import { Assembly, box, rod, soft } from '../shapes';
import { batterySpots, buildWorld, clearDistance, openSpot, pushOut } from './world';
import { motion, stick } from './input';
const WALK = 1.7, RUN = 3, GRAVITY = 9.8, HOP = 2.6, HEAD = .62;
const turnTo = (from: number, to: number, amount: number) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from)) * amount;
function useRobotParts() {
  const parts = useMemo(() => {
    const shell = plain('#f3f1ea', .28), trim = plain('#e07a3f', .35), dark = plain('#14181b', .12), joint = blackMetal();
    const cone = (r: number, h: number) => rod(r, h, r * .82, 32);
    const body = new Assembly()
      .add(shell, soft(.27, .25, .21, .085, 6), [0, .3, 0]).add(trim, soft(.276, .035, .216, .017, 3), [0, .235, 0])
      .add(dark, soft(.11, .065, .02, .012), [0, .335, .1]).add(glow('#7fe7ff', 1.4), box(.07, .012, .012), [0, .345, .107]).add(glow('#ffb36b', 1.4), box(.045, .01, .012), [-.012, .322, .107])
      .add(shell, soft(.17, .17, .07, .03, 4), [0, .32, -.125]).add(joint, cone(.055, .05), [0, .44, 0]);
    const head = new Assembly()
      .add(shell, soft(.34, .235, .26, .1, 7), [0, .115, 0]).add(dark, soft(.27, .145, .04, .06, 5), [0, .115, .12])
      .add(joint, rod(.007, .09), [.09, .26, -.02]).add(glow('#ffb36b', 2), new THREE.SphereGeometry(.018, 16, 12), [.09, .31, -.02]);
    for (const s of [-1, 1]) head.add(trim, rod(.045, .03, .045, 28), [s * .175, .115, 0], [0, 0, Math.PI / 2]).add(joint, rod(.022, .036, .022, 20), [s * .18, .115, 0], [0, 0, Math.PI / 2]);
    const eyes = new Assembly();
    for (const s of [-1, 1]) eyes.add(glow('#7fe7ff', 2.4), soft(.045, .062, .01, .02, 5), [s * .06, 0, 0]);
    const leg = new Assembly().add(joint, rod(.026, .11), [0, -.055, 0]).add(shell, soft(.095, .06, .145, .028, 5), [0, -.125, .018]).add(trim, soft(.098, .016, .148, .007, 2), [0, -.147, .018]);
    const arm = new Assembly().add(joint, new THREE.SphereGeometry(.032, 18, 14)).add(shell, soft(.055, .13, .06, .026, 5), [0, -.075, 0]).add(brass(), new THREE.TorusGeometry(.024, .009, 10, 20, Math.PI * 1.45), [0, -.16, 0], [0, 0, Math.PI * .775 + Math.PI]);
    return { body: body.parts(), head: head.parts(), eyes: eyes.parts(), legs: [leg.parts(), leg.parts()], arms: [arm.parts(), arm.parts()] };
  }, []);
  return parts;
}
/** A soft dark patch under the robot: cheaper than redrawing every shadow as it walks. */
function useBlob() {
  const texture = useMemo(() => {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 64;
    const c = canvas.getContext('2d')!, g = c.createRadialGradient(32, 32, 4, 32, 32, 32);
    g.addColorStop(0, 'rgba(0,0,0,.62)'); g.addColorStop(.55, 'rgba(0,0,0,.3)'); g.addColorStop(1, 'rgba(0,0,0,0)');
    c.fillStyle = g; c.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(canvas);
  }, []);
  useEffect(() => () => texture.dispose(), [texture]);
  return texture;
}
interface RobotProps { plan: FloorPlan; furnished: boolean; room: Room | null; found: string[]; onRoom: (id: string | null) => void; onFind: (roomId: string) => void }
/** Drives a small robot with the camera behind it. One battery waits in every room. */
export function Robot({ plan, furnished, room, found, onRoom, onFind }: RobotProps) {
  const camera = useThree(s => s.camera), canvas = useThree(s => s.gl.domElement), parts = useRobotParts(), blob = useBlob();
  const world = useMemo(() => buildWorld(plan, furnished), [plan, furnished]);
  const cells = useMemo(() => batterySpots(world), [world]);
  const robot = useRef<THREE.Group>(null), torso = useRef<THREE.Group>(null), head = useRef<THREE.Group>(null), eyes = useRef<THREE.Group>(null), shade = useRef<THREE.Mesh>(null);
  const legs = useRef<(THREE.Group | null)[]>([]), arms = useRef<(THREE.Group | null)[]>([]);
  const keys = useRef(new Set<string>());
  const at = useRef({ x: 0, y: 0, height: 0, fall: 0, vx: 0, vy: 0, facing: 0, stride: 0, yaw: 0, pitch: .3, zoom: 2.1, reach: 1, look: new THREE.Vector3(), room: '', placed: false, dragged: 0, still: 0 });
  const target = room?.id ?? '';
  useEffect(() => {
    // Stand in the room that was picked; when the robot itself walked there, leave it be.
    const s = at.current;
    if (s.placed && (!target || target === s.room)) return;
    const start = plan.rooms.find(r => r.id === target) ?? plan.rooms.find(r => !r.outdoor) ?? plan.rooms[0];
    const middle: Point2D = cells.find(c => c.id === start?.id) ?? (start && openSpot(world, start)) ?? { x: plan.plot.width / 2, y: plan.plot.length / 2 };
    // Begin a step away from the battery, facing the most open way.
    let best = 0, open = -1;
    for (let i = 0; i < 16; i++) { const a = i * Math.PI / 8, d = clearDistance(world, middle, Math.sin(a), Math.cos(a), 6, .5) + clearDistance(world, middle, -Math.sin(a), -Math.cos(a), 2.2, .5); if (d > open) { open = d; best = a; } }
    const p = pushOut(world, { x: middle.x - Math.sin(best) * .7, y: middle.y - Math.cos(best) * .7 });
    const spot = start && !pointInPolygon(p, start.boundary) ? middle : p;
    Object.assign(s, { x: spot.x, y: spot.y, vx: 0, vy: 0, height: 0, fall: 0, facing: best, yaw: best, room: start?.id ?? '', placed: true, reach: 1 });
    s.look.set(s.x, HEAD, s.y);
  }, [plan, world, cells, target]);
  useEffect(() => {
    const held = keys.current, typing = (e: Event) => (e.target as Element | null)?.closest?.('input,select,textarea,[contenteditable]');
    (document.activeElement as HTMLElement | null)?.blur?.(); // or Space would press the last button again
    const down = (e: KeyboardEvent) => { if (typing(e) || e.ctrlKey || e.metaKey || e.altKey) return; if (e.code in KEY_TO_DIRECTION || e.code === 'Space' || e.code.startsWith('Shift')) { if (!e.code.startsWith('Shift')) e.preventDefault(); held.add(e.code); } };
    const up = (e: KeyboardEvent) => { held.delete(e.code); }, clear = () => held.clear();
    let pointer = -1, px = 0, py = 0;
    const press = (e: PointerEvent) => { if (pointer !== -1) return; pointer = e.pointerId; px = e.clientX; py = e.clientY; try { canvas.setPointerCapture(e.pointerId); } catch { /* the pointer has already gone */ } };
    const drag = (e: PointerEvent) => { if (e.pointerId !== pointer) return; const s = at.current; s.yaw -= (e.clientX - px) * .006; s.pitch = THREE.MathUtils.clamp(s.pitch + (e.clientY - py) * .004, -.1, 1.05); s.dragged = 1.6; px = e.clientX; py = e.clientY; };
    const release = (e: PointerEvent) => { if (e.pointerId === pointer) pointer = -1; };
    const wheel = (e: WheelEvent) => { e.preventDefault(); at.current.zoom = THREE.MathUtils.clamp(at.current.zoom * (1 + e.deltaY * .001), 1, 4); };
    // The page must not scroll or select while the canvas is being dragged.
    // oxlint-disable-next-line react/immutability
    canvas.style.touchAction = 'none';
    window.addEventListener('keydown', down); window.addEventListener('keyup', up); window.addEventListener('blur', clear);
    canvas.addEventListener('pointerdown', press); canvas.addEventListener('pointermove', drag); canvas.addEventListener('pointerup', release); canvas.addEventListener('pointercancel', release); canvas.addEventListener('wheel', wheel, { passive: false });
    return () => {
      canvas.style.touchAction = ''; motion.busy = false; stick.x = stick.y = 0; stick.jump = false; held.clear();
      window.removeEventListener('keydown', down); window.removeEventListener('keyup', up); window.removeEventListener('blur', clear);
      canvas.removeEventListener('pointerdown', press); canvas.removeEventListener('pointermove', drag); canvas.removeEventListener('pointerup', release); canvas.removeEventListener('pointercancel', release); canvas.removeEventListener('wheel', wheel);
    };
  }, [canvas]);
  useFrame((_, elapsed) => {
    const s = at.current, dt = Math.min(elapsed, .1), held = keys.current;
    if (!s.placed || !robot.current) return;
    let right = stick.x, forward = stick.y;
    for (const code of held) { const d = KEY_TO_DIRECTION[code]; if (d) { right += d.right; forward += d.forward; } }
    const push = Math.min(1, Math.hypot(right, forward)), speed = push * (held.has('ShiftLeft') || held.has('ShiftRight') ? RUN : WALK);
    let wantX = 0, wantY = 0;
    if (push > .05) {
      const heading = s.yaw + Math.atan2(-right, forward);
      wantX = Math.sin(heading) * speed; wantY = Math.cos(heading) * speed;
      s.facing = turnTo(s.facing, heading, 1 - Math.exp(-11 * dt));
      // The camera swings round behind, unless the player has just turned it.
      if (s.dragged <= 0 && forward > -.3) s.yaw = turnTo(s.yaw, heading, 1 - Math.exp(-1.5 * dt));
    }
    s.dragged -= dt;
    const grip = 1 - Math.exp(-12 * dt);
    s.vx += (wantX - s.vx) * grip; s.vy += (wantY - s.vy) * grip;
    // Short steps, so a slow frame cannot carry the robot through a wall.
    const steps = Math.max(1, Math.ceil(Math.hypot(s.vx, s.vy) * dt / .08)), from = { x: s.x, y: s.y };
    for (let i = 0; i < steps; i++) { const p = pushOut(world, { x: s.x + s.vx * dt / steps, y: s.y + s.vy * dt / steps }); s.x = p.x; s.y = p.y; }
    s.x = THREE.MathUtils.clamp(s.x, -8, plan.plot.width + 8); s.y = THREE.MathUtils.clamp(s.y, -8, plan.plot.length + 8);
    const moved = Math.hypot(s.x - from.x, s.y - from.y);
    if ((held.has('Space') || stick.jump) && s.height === 0) s.fall = HOP;
    stick.jump = false;
    if (s.fall || s.height) { s.height += s.fall * dt; s.fall -= GRAVITY * dt; if (s.height <= 0) s.height = s.fall = 0; }
    const outdoors = !plan.rooms.some(r => pointInPolygon({ x: s.x, y: s.y }, r.boundary));
    s.stride += moved * 13;
    const swing = Math.min(1, moved / Math.max(dt, .001) / WALK) * .75, wave = Math.sin(s.stride) * swing;
    robot.current.position.set(s.x, s.height, s.y);
    robot.current.rotation.y = s.facing;
    legs.current.forEach((leg, i) => { if (leg) leg.rotation.x = i ? wave : -wave; });
    arms.current.forEach((arm, i) => { if (arm) { arm.rotation.x = (i ? -wave : wave) * .9 - s.height * 3; arm.rotation.z = (i ? 1 : -1) * (.12 + s.height * 3); } });
    if (torso.current) { torso.current.position.y = Math.abs(Math.cos(s.stride)) * .018 * swing; torso.current.rotation.x = swing * .09; }
    if (head.current) head.current.rotation.y = THREE.MathUtils.clamp(Math.atan2(Math.sin(s.yaw - s.facing), Math.cos(s.yaw - s.facing)), -.7, .7) * .6;
    if (shade.current) { shade.current.position.set(s.x, outdoors ? -.006 : .021, s.y); shade.current.scale.setScalar(1 - Math.min(.5, s.height)); }
    // Camera: behind and above, pulled in where a wall is in the way.
    const flat = Math.cos(s.pitch) * s.zoom, wantedHeight = Math.min(2.4, HEAD + .18 + Math.sin(s.pitch) * s.zoom);
    const reach = clearDistance(world, s, -Math.sin(s.yaw), -Math.cos(s.yaw), flat, wantedHeight);
    s.reach = reach < s.reach ? reach : THREE.MathUtils.damp(s.reach, reach, 4, dt);
    s.look.x = s.x; s.look.z = s.y; s.look.y = THREE.MathUtils.damp(s.look.y, HEAD + .12 + s.height * .4, 10, dt);
    // Too close to see over the robot: rise and look down past it.
    const squeeze = 1 - Math.min(1, s.reach / Math.max(.5, flat));
    camera.position.set(s.x - Math.sin(s.yaw) * s.reach, Math.min(2.45, wantedHeight + squeeze * .45), s.y - Math.cos(s.yaw) * s.reach);
    camera.lookAt(s.look.x + Math.sin(s.yaw) * .5, s.look.y, s.look.z + Math.cos(s.yaw) * .5);
    s.still = moved > 1e-4 || s.height > 0 || push > .05 ? 0 : s.still + dt;
    motion.busy = s.still < .25;
    const here = plan.rooms.find(r => pointInPolygon({ x: s.x, y: s.y }, r.boundary));
    if (here && here.id !== s.room) { s.room = here.id; onRoom(here.id); }
    const cell = cells.find(c => !found.includes(c.id) && Math.hypot(c.x - s.x, c.y - s.y) < .38);
    if (cell) onFind(cell.id);
  });
  return <>
    <group ref={robot} name="robot"><group ref={torso}><Still parts={parts.body}/>
      <group ref={head} position={[0, .455, 0]}><Still parts={parts.head}/><group ref={eyes} position={[0, .118, .142]}><Still parts={parts.eyes}/></group></group>
      {parts.arms.map((p, i) => <group key={i} ref={g => { arms.current[i] = g; }} position={[(i ? 1 : -1) * .165, .375, 0]}><Still parts={p}/></group>)}</group>
      {parts.legs.map((p, i) => <group key={i} ref={g => { legs.current[i] = g; }} position={[(i ? 1 : -1) * .07, .19, 0]}><Still parts={p}/></group>)}
    </group>
    <mesh ref={shade} rotation={[-Math.PI / 2, 0, 0]} renderOrder={2}><planeGeometry args={[.62, .62]}/><meshBasicMaterial map={blob} transparent depthWrite={false} toneMapped={false}/></mesh>
    {cells.filter(c => !found.includes(c.id)).map(c => <Battery key={c.id} x={c.x} y={c.y}/>)}
  </>;
}
/** Parts that cast no shadow map shadow, because the maps are not redrawn while the robot walks. */
function Still({ parts }: { parts: ReturnType<Assembly['parts']> }) {
  return <>{parts.map((p, i) => <mesh key={i} geometry={p.geometry} material={p.material} receiveShadow/>)}</>;
}
function Battery({ x, y }: { x: number; y: number }) {
  const parts = useMemo(() => new Assembly()
    .add(plain('#2d3336', .35), rod(.05, .03, .05, 28), [0, .235, 0]).add(glow('#8dffb0', 1.8), rod(.045, .13, .045, 28), [0, .155, 0]).add(plain('#2d3336', .35), rod(.05, .03, .05, 28), [0, .075, 0])
    .add(blackMetal(), rod(.018, .02), [0, .26, 0]).add(glow('#8dffb0', .9), new THREE.TorusGeometry(.13, .006, 8, 40), [0, .024, 0], [Math.PI / 2, 0, 0]).parts(), []);
  return <group position={[x, 0, y]}><Parts parts={parts}/></group>;
}
