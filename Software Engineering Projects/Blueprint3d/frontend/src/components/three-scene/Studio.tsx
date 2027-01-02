import { useEffect, useMemo, useRef } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { GTAOPass } from 'three/examples/jsm/postprocessing/GTAOPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import type { FloorPlan } from '../../types/floorPlan';
import { lampSpot } from './decorLayout';
import { motion } from './robot/input';
import { sky } from './library';
/**
* Light and rendering for the 3D view.
*
* A moving view is drawn once per frame: sun, sky light and contact shading.
* A still view is then refined: each further frame moves the sun within its
* disc, takes the sky's light from another direction and shifts the lamp, and
* the frames are averaged. That gives soft shadows and daylight that falls off
* into a room, at the cost of ordinary frames, and stops when it is done.
*/
const SUN = new THREE.Vector3(-.62, .82, .55).normalize();
const SKY_AZIMUTH = Math.atan2(SUN.z, SUN.x);
const SUN_IN_PICTURE = .0825 * Math.PI * 2; // where the sky photograph has its sun
const LOOK = {
  // `sky` is the shadowless part of the sky's light, `dome` the part sampled with shadows.
  outside: { sun: 3.4, sky: 1.5, refinedSky: .75, dome: 3.4, lamp: 0, bounce: 0, exposure: 1.18, samples: 72, contact: .9, refinedContact: .6 },
  inside: { sun: 4.5, sky: .95, refinedSky: .8, dome: 6, lamp: 3.4, bounce: .85, exposure: 1.12, samples: 96, contact: 1, refinedContact: .8 },
};
/** How a moving view is drawn, best first: share of full resolution, and contact shading or not. */
const LIVE = [{ scale: 1, contact: true }, { scale: 1, contact: false }, { scale: .72, contact: false }, { scale: .55, contact: false }];
let level = 0; // kept between views, so a slow computer only has to be found out once
const halton = (index: number, base: number) => { let f = 1, r = 0; for (let i = index; i > 0; i = Math.floor(i / base)) { f /= base; r += f * (i % base); } return r; };
class StudioRenderer {
  sun = new THREE.DirectionalLight('#fff0dc', 3);
  dome = new THREE.DirectionalLight('#eef2f6', 0);
  lamp = new THREE.PointLight('#ffeedb', 0, 9, 1.6);
  /** Light handed on by walls and floors, which shadow maps know nothing of. */
  bounce = new THREE.HemisphereLight('#ffffff', '#f6e9da', 0);
  private composer: EffectComposer;
  private contact: GTAOPass;
  private output = new OutputPass();
  private sums: THREE.WebGLRenderTarget[];
  private average = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: { previous: { value: null }, current: { value: null }, weight: { value: 1 } }, depthTest: false, depthWrite: false,
    vertexShader: 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}',
    // Clamping one frame's highlights keeps sparkle out of the average.
    fragmentShader: 'uniform sampler2D previous,current;uniform float weight;varying vec2 vUv;void main(){gl_FragColor=mix(texture2D(previous,vUv),min(texture2D(current,vUv),vec4(12.)),weight);}',
  }));
  private done = 0;
  private view = new Float32Array(33);
  private size = new THREE.Vector2();
  private centre = new THREE.Vector3();
  private reach = 10;
  private lampHome = new THREE.Vector3();
  private shadowsStale = true;
  private look = LOOK.outside;
  private live: EffectComposer;
  private liveContact: GTAOPass;
  private pace: number[] = [];
  private last = 0;
  private gl: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.Camera;
  constructor(gl: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera) {
    this.gl = gl;
    this.scene = scene;
    this.camera = camera;
    this.composer = new EffectComposer(gl, new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 }));
    this.composer.renderToScreen = false;
    const contact = (samples: number) => {
      const pass = new GTAOPass(scene, camera, 4, 4);
      pass.updateGtaoMaterial({ radius: .45, distanceExponent: 1.4, thickness: 1, scale: 1.15, samples, distanceFallOff: 1, screenSpaceRadius: false });
      pass.updatePdMaterial({ lumaPhi: 10, depthPhi: 2, normalPhi: 3, radius: 5, radiusExponent: 1, rings: 2, samples });
      return pass;
    };
    this.contact = contact(6); // few are enough: many frames are averaged
    this.composer.addPass(new RenderPass(scene, camera));
    this.composer.addPass(this.contact);
    this.live = new EffectComposer(gl, new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 }));
    this.live.renderToScreen = false;
    this.liveContact = contact(12);
    this.live.addPass(new RenderPass(scene, camera));
    this.live.addPass(this.liveContact);
    this.output.renderToScreen = true;
    this.sums = [0, 1].map(() => new THREE.WebGLRenderTarget(4, 4, { type: THREE.FloatType, depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter }));
    for (const light of [this.sun, this.dome]) {
      light.castShadow = true;
      light.shadow.mapSize.set(2048, 2048);
      light.shadow.normalBias = .025;
      light.shadow.bias = -.0001;
      light.shadow.autoUpdate = false;
      scene.add(light, light.target);
    }
    this.lamp.castShadow = true;
    this.lamp.shadow.mapSize.set(512, 512);
    this.lamp.shadow.normalBias = .03;
    this.lamp.shadow.radius = 4;
    this.lamp.shadow.autoUpdate = false;
    scene.add(this.lamp, this.bounce);
  }
  arrange(plan: FloorPlan, inside: boolean, lamp: THREE.Vector3 | null) {
    const { width, length } = plan.plot;
    this.centre.set(width / 2, 0, length / 2);
    this.reach = Math.hypot(width, length) / 2 + 1.5;
    this.look = inside ? LOOK.inside : LOOK.outside;
    for (const light of [this.sun, this.dome]) {
      light.target.position.copy(this.centre);
      light.target.updateMatrixWorld();
      const c = light.shadow.camera;
      c.left = c.bottom = -this.reach; c.right = c.top = this.reach; c.near = 1; c.far = 90;
      c.updateProjectionMatrix();
    }
    this.bounce.intensity = this.look.bounce;
    this.lamp.visible = !!lamp && inside;
    if (lamp)
      this.lampHome.copy(lamp);
    this.gl.toneMappingExposure = this.look.exposure;
    this.restart();
  }
  /** Something in the scene changed: shadows and the refined picture are out of date. */
  restart() { this.done = 0; this.shadowsStale = true; }
  private aim(light: THREE.DirectionalLight, x: number, y: number, z: number) {
    light.position.set(x, y, z).multiplyScalar(45).add(this.centre);
    light.shadow.needsUpdate = true;
  }
  private restingLight() {
    this.aim(this.sun, SUN.x, SUN.y, SUN.z);
    this.sun.intensity = this.look.sun;
    this.dome.visible = false;
    this.lamp.position.copy(this.lampHome);
    this.lamp.intensity = this.look.lamp;
    this.lamp.shadow.needsUpdate = true;
    this.scene.environmentIntensity = this.look.sky;
  }
  private sampleLight(i: number, count: number) {
    const a = halton(i + 1, 2) * Math.PI * 2, r = Math.sqrt(halton(i + 1, 3)) * .022;
    this.aim(this.sun, SUN.x + Math.cos(a) * r, SUN.y, SUN.z + Math.sin(a) * r);
    // Even directions over the upper half of the sky.
    const up = .06 + .94 * ((i * 37 % count) + .5) / count, turn = halton(i + 1, 5) * Math.PI * 2, flat = Math.sqrt(1 - up * up);
    this.dome.visible = true;
    this.dome.intensity = this.look.dome;
    this.aim(this.dome, flat * Math.cos(turn), up, flat * Math.sin(turn));
    if (this.lamp.visible) {
      this.lamp.position.copy(this.lampHome).add(new THREE.Vector3(halton(i + 1, 2) - .5, (halton(i + 1, 7) - .5) * .4, halton(i + 1, 3) - .5).multiplyScalar(.45));
      this.lamp.shadow.needsUpdate = true;
    }
    this.scene.environmentIntensity = this.look.refinedSky;
  }
  private moved() {
    const now = [...this.camera.matrixWorld.elements, ...this.camera.projectionMatrix.elements];
    const changed = now.some((v, i) => Math.abs(v - this.view[i]) > 1e-5);
    this.view.set(now);
    return changed;
  }
  private resize() {
    const next = this.gl.getDrawingBufferSize(new THREE.Vector2());
    if (next.equals(this.size))
      return;
    this.size.copy(next);
    this.composer.setPixelRatio(1);
    this.composer.setSize(next.x, next.y);
    this.sums.forEach(t => t.setSize(next.x, next.y));
    this.sizeLive();
    this.output.setSize(next.x, next.y);
    this.done = 0;
  }
  private sizeLive() {
    const { scale, contact } = LIVE[level];
    this.live.setPixelRatio(1);
    this.live.setSize(Math.round(this.size.x * scale), Math.round(this.size.y * scale));
    this.liveContact.enabled = contact;
  }
  /** Steps down while frames take too long to feel smooth. */
  private keepPace(took: number) {
    if (took > 400) { // a pause or a one-off hitch, not a slow frame
      this.pace = [];
      return;
    }
    this.pace.push(took);
    if (this.pace.length < 12)
      return;
    const usual = this.pace.sort((a, b) => a - b)[6];
    this.pace = [];
    if (usual > 30 && level < LIVE.length - 1) {
      level = Math.min(LIVE.length - 1, level + (usual > 75 ? 2 : 1));
      this.sizeLive();
    }
  }
  private show(texture: THREE.Texture) {
    this.output.render(this.gl, null as unknown as THREE.WebGLRenderTarget, { texture } as THREE.WebGLRenderTarget, 0, false);
  }
  /** Draws one frame. Returns true while the picture is still being refined. */
  draw(wanted: boolean): boolean {
    const refine = wanted && !motion.busy;
    this.resize();
    this.camera.updateMatrixWorld();
    const moving = this.moved(), count = this.look.samples, now = performance.now(), took = now - this.last;
    this.last = now;
    if (moving || this.shadowsStale || !refine) {
      if (this.done || this.shadowsStale)
        this.restingLight();
      this.done = 0;
      this.shadowsStale = false;
      if (moving || motion.busy)
        this.keepPace(took);
      this.liveContact.blendIntensity = this.look.contact;
      this.live.render();
      this.show(this.live.readBuffer.texture);
      return refine;
    }
    if (this.done >= count)
      return false;
    const camera = this.camera as THREE.PerspectiveCamera, i = this.done;
    this.sampleLight(i, count);
    camera.setViewOffset(this.size.x, this.size.y, halton(i + 1, 2) - .5, halton(i + 1, 3) - .5, this.size.x, this.size.y);
    this.contact.blendIntensity = this.look.refinedContact;
    this.composer.render();
    camera.clearViewOffset();
    const material = this.average.material as THREE.ShaderMaterial, [from, to] = i % 2 ? this.sums : [this.sums[1], this.sums[0]];
    material.uniforms.previous.value = from.texture;
    material.uniforms.current.value = this.composer.readBuffer.texture;
    material.uniforms.weight.value = 1 / (i + 1);
    this.gl.setRenderTarget(to);
    this.average.render(this.gl);
    this.gl.setRenderTarget(null);
    this.done++;
    // The first few samples are blotchy, so the moving picture stays up until they settle.
    if (this.done >= 12)
      this.show(to.texture);
    return this.done < count;
  }
  dispose() {
    for (const light of [this.sun, this.dome, this.lamp, this.bounce]) {
      this.scene.remove(light);
      light.dispose();
    }
    this.scene.remove(this.sun.target, this.dome.target);
    this.sums.forEach(t => t.dispose());
    this.contact.dispose();
    this.liveContact.dispose();
    this.live.dispose();
    this.output.dispose();
    this.composer.dispose();
    this.average.dispose();
  }
}
/** `refine` is off while recording or dragging objects, when every frame differs. `revision` changes with the scene. */
export function Studio({ plan, inside, roomId, refine, revision }: { plan: FloorPlan; inside: boolean; roomId: string | null; refine: boolean; revision: unknown }) {
  const gl = useThree(s => s.gl), scene = useThree(s => s.scene), camera = useThree(s => s.camera), invalidate = useThree(s => s.invalidate);
  const studio = useRef<StudioRenderer | null>(null);
  const lamp = useMemo(() => {
    const room = plan.rooms.find(r => r.id === roomId), spot = room && !room.outdoor ? lampSpot(plan, room.id) : null;
    return spot ? new THREE.Vector3(spot.x, (room?.ceilingHeight ?? 2.8) - .95, spot.y) : null;
  }, [plan, roomId]);
  useEffect(() => {
    const made = studio.current = new StudioRenderer(gl, scene, camera);
    // Three.js renderers and scenes are mutable by design.
    // oxlint-disable-next-line react/immutability
    gl.toneMapping = THREE.NeutralToneMapping;
    const generator = new THREE.PMREMGenerator(gl), light = sky.light ? generator.fromEquirectangular(sky.light) : null;
    // oxlint-disable-next-line react/immutability
    scene.environment = light?.texture ?? null;
    scene.environmentRotation.y = scene.backgroundRotation.y = SUN_IN_PICTURE - SKY_AZIMUTH;
    generator.dispose();
    return () => { made.dispose(); light?.dispose(); scene.environment = null; studio.current = null; };
  }, [gl, scene, camera]);
  useEffect(() => {
    // oxlint-disable-next-line react/immutability
    scene.background = inside && sky.view ? sky.view : new THREE.Color('#e4e8df').multiplyScalar(1 / LOOK.outside.exposure);
    scene.backgroundIntensity = 1.15;
    studio.current?.arrange(plan, inside, lamp);
    invalidate();
  }, [gl, scene, camera, plan, inside, lamp, invalidate]);
  useEffect(() => { studio.current?.restart(); invalidate(); }, [revision, refine, invalidate]);
  useFrame(() => { if (studio.current?.draw(refine)) invalidate(); }, 1);
  return null;
}
