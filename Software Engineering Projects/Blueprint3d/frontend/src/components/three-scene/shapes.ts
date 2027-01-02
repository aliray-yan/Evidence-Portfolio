import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
export type Vec = [number, number, number];
/**
* Projects UVs in metres from the side each triangle faces, so scanned
* surfaces keep their true scale on any shape. `grain` is the axis wood grain
* follows (texture V); it defaults to the longest side.
*/
export function metricUV(source: THREE.BufferGeometry, grain?: 0 | 1 | 2, shift = 0) {
  const geometry = source.index ? source.toNonIndexed() : source;
  geometry.computeBoundingBox();
  const size = geometry.boundingBox!.getSize(new THREE.Vector3()).toArray();
  const along = grain ?? size.indexOf(Math.max(...size));
  const position = geometry.attributes.position, uv = new Float32Array(position.count * 2);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < position.count; i += 3) {
    a.fromBufferAttribute(position, i); b.fromBufferAttribute(position, i + 1); c.fromBufferAttribute(position, i + 2);
    const n = b.clone().sub(a).cross(c.clone().sub(a)).toArray().map(Math.abs);
    const facing = n.indexOf(Math.max(...n)), [p, q] = [0, 1, 2].filter(axis => axis !== facing);
    const [u, v] = p === along ? [q, p] : [p, q];
    [a, b, c].forEach((point, k) => { uv[(i + k) * 2] = point.getComponent(u) + shift; uv[(i + k) * 2 + 1] = point.getComponent(v) + shift * 1.7; });
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  for (const name of Object.keys(geometry.attributes))
    if (!['position', 'normal', 'uv'].includes(name))
      geometry.deleteAttribute(name);
  return geometry;
}
export const box = (w: number, h: number, d: number) => new THREE.BoxGeometry(w, h, d);
export const soft = (w: number, h: number, d: number, radius = .02, segments = 3) => new RoundedBoxGeometry(w, h, d, segments, Math.min(radius, w / 2.01, h / 2.01, d / 2.01));
export const rod = (radius: number, height: number, bottom = radius, sides = 20) => new THREE.CylinderGeometry(radius, bottom, height, sides);
export const turned = (profile: [number, number][], sides = 40) => new THREE.LatheGeometry(profile.map(([x, y]) => new THREE.Vector2(x, y)), sides);
/** A filled cushion: rounded sides, a crowned top and slightly pulled-in corners. */
export function cushion(w: number, h: number, d: number, crown = .25, wrinkle = .004) {
  const geometry = new RoundedBoxGeometry(w, h, d, 10, Math.min(h * .42, w * .2, d * .2));
  const p = geometry.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i) / (w / 2), y = p.getY(i), z = p.getZ(i) / (d / 2);
    const dome = Math.max(0, 1 - x * x) * Math.max(0, 1 - z * z);
    p.setXYZ(i, p.getX(i) * (1 - .025 * z * z), y + Math.sign(y) * h * crown * (dome - .35) + wrinkle * Math.sin(x * 9 + z * 4) * dome, p.getZ(i) * (1 - .025 * x * x));
  }
  return smooth(geometry);
}
/** A pillow: thick in the middle, thin at the seam, with pointed corners. */
export function pillow(w: number, h: number, d: number) {
  const geometry = new THREE.SphereGeometry(1, 36, 24), p = geometry.attributes.position;
  for (let i = 0; i < p.count; i++) {
    let x = p.getX(i), z = p.getZ(i);
    const y = p.getY(i), reach = Math.hypot(x, z) || 1, square = reach / Math.max(Math.abs(x), Math.abs(z), 1e-6);
    const pull = 1 + (square - 1) * .82; // circle towards square
    x *= pull; z *= pull;
    const crease = .03 * Math.sin(8 * Math.atan2(z, x)) * reach;
    p.setXYZ(i, x * w / 2, (Math.sign(y) * Math.abs(y) ** .8 * (1 - .25 * reach) + crease) * h / 2, z * d / 2);
  }
  return smooth(geometry);
}
/** Shared normals across the joins that box-like geometries leave open. */
export function smooth(geometry: THREE.BufferGeometry) {
  const flat = geometry.index ? geometry.toNonIndexed() : geometry, p = flat.attributes.position;
  const sums = new Map<string, THREE.Vector3>(), keys: string[] = [];
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < p.count; i += 3) {
    a.fromBufferAttribute(p, i); b.fromBufferAttribute(p, i + 1); c.fromBufferAttribute(p, i + 2);
    const n = b.clone().sub(a).cross(c.clone().sub(a));
    for (const v of [a, b, c]) {
      const key = `${Math.round(v.x * 5e3)},${Math.round(v.y * 5e3)},${Math.round(v.z * 5e3)}`;
      keys.push(key);
      sums.set(key, (sums.get(key) ?? new THREE.Vector3()).add(n));
    }
  }
  const normals = new Float32Array(p.count * 3);
  keys.forEach((key, i) => sums.get(key)!.clone().normalize().toArray(normals, i * 3));
  flat.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
  return flat;
}
export interface Part { material: THREE.Material; geometry: THREE.BufferGeometry }
/** Collects pieces and joins those sharing a material, so an object costs few draw calls. */
export class Assembly {
  private groups = new Map<THREE.Material, THREE.BufferGeometry[]>();
  private count = 0;
  add(material: THREE.Material, geometry: THREE.BufferGeometry, at: Vec = [0, 0, 0], turn: Vec = [0, 0, 0], grain?: 0 | 1 | 2) {
    const piece = metricUV(geometry, grain, this.count++ * .37);
    piece.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(...at), new THREE.Quaternion().setFromEuler(new THREE.Euler(...turn)), new THREE.Vector3(1, 1, 1)));
    const list = this.groups.get(material);
    if (list)
      list.push(piece);
    else
      this.groups.set(material, [piece]);
    return this;
  }
  parts(): Part[] {
    return [...this.groups].map(([material, pieces]) => {
      const geometry = mergeGeometries(pieces)!;
      pieces.forEach(p => p.dispose());
      return { material, geometry };
    });
  }
}
