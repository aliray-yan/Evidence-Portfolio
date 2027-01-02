import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { HDRLoader } from 'three/examples/jsm/loaders/HDRLoader.js';
/**
* Photo-scanned surfaces and small models, loaded once and shared by every
* mesh. Files and licences: frontend/public/3d/CREDITS.txt.
*/
/** Real-world width of one texture repeat, in metres. All UVs are in metres. */
const SURFACES = { 'floor-oak': 1.7, oak: .9, walnut: .9, linen: .4, wool: .35, stone: 2.4, plaster: 1.8, grass: 3.2, paving: 1.8, tile: 1.8 } as const;
export type Surface = keyof typeof SURFACES;
const MODELS = ['plant', 'armchair', 'coffee-table', 'pendant', 'vase', 'picture'] as const;
export type ModelName = typeof MODELS[number];
const textures = new Map<string, THREE.Texture>();
const models = new Map<ModelName, THREE.Group>();
export const sky: { light?: THREE.DataTexture; view?: THREE.Texture } = {};
const url = (file: string) => `${import.meta.env.BASE_URL}3d/${file}`;
let loading: Promise<void> | undefined;
/** A file that fails to load leaves its surface plain rather than stopping the view. */
export function loadLibrary() {
  loading ??= (async () => {
    const images = new THREE.TextureLoader(), jobs: Promise<unknown>[] = [];
    for (const [name, metres] of Object.entries(SURFACES))
      for (const map of name === 'wool' ? ['normal', 'rough'] : ['color', 'normal', 'rough'])
        jobs.push(images.loadAsync(url(`${name}-${map}.webp`)).then(texture => {
          texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
          texture.repeat.setScalar(1 / metres);
          texture.anisotropy = 8;
          if (map === 'color')
            texture.colorSpace = THREE.SRGBColorSpace;
          textures.set(`${name}-${map}`, texture);
        }));
    const gltf = new GLTFLoader();
    for (const name of MODELS)
      jobs.push(gltf.loadAsync(url(`${name}.glb`)).then(file => {
        file.scene.traverse(o => { if (o instanceof THREE.Mesh) { o.castShadow = o.receiveShadow = true; if (o.material.name === 'hanging_picture_frame_02_glass') o.visible = false; } });
        models.set(name, file.scene);
      }));
    jobs.push(new HDRLoader().loadAsync(url('sky-light.hdr')).then(t => { t.mapping = THREE.EquirectangularReflectionMapping; sky.light = t; }));
    jobs.push(images.loadAsync(url('sky.jpg')).then(t => { t.mapping = THREE.EquirectangularReflectionMapping; t.colorSpace = THREE.SRGBColorSpace; sky.view = t; }));
    const failed = (await Promise.allSettled(jobs)).filter(r => r.status === 'rejected').length;
    if (failed)
      console.warn(`${failed} of ${jobs.length} 3D files did not load; those surfaces stay plain.`);
  })();
  return loading;
}
export const getModel = (name: ModelName) => models.get(name);

const cache = new Map<string, THREE.Material>();
function shared<T extends THREE.Material>(key: string, make: () => T): T {
  let material = cache.get(key);
  if (!material)
    cache.set(key, material = make());
  return material as T;
}
/** A scanned surface, optionally tinted. Shadows are cast from lit faces: from hidden ones, light would leak in at the edges of thin walls. */
export function surface(name: Surface, color = '#ffffff', options: THREE.MeshStandardMaterialParameters = {}) {
  return shared(`${name}|${color}|${JSON.stringify(options)}`, () => new THREE.MeshStandardMaterial({
    color, map: textures.get(`${name}-color`) ?? null, normalMap: textures.get(`${name}-normal`) ?? null, roughnessMap: textures.get(`${name}-rough`) ?? null, shadowSide: THREE.FrontSide, ...options,
  }));
}
export function plain(color: string, roughness = .6, metalness = 0) {
  return shared(`plain|${color}|${roughness}|${metalness}`, () => new THREE.MeshStandardMaterial({ color, roughness, metalness, shadowSide: THREE.FrontSide }));
}
export const fabric = (color: string) => surface('linen', color, { roughness: 1, normalScale: new THREE.Vector2(.9, .9) });
export const wool = (color: string) => surface('wool', color, { roughness: 1, normalScale: new THREE.Vector2(1.6, 1.6) });
export const oak = (tint?: string) => surface('oak', tint, { roughness: .8 });
export const walnut = (tint?: string) => surface('walnut', tint, { roughness: .75 });
export const chrome = () => plain('#d9dcde', .16, 1);
export const brass = () => plain('#b8955a', .32, 1);
export const blackMetal = () => plain('#23262a', .45, .6);
export const ceramic = (color = '#f6f5f1') => plain(color, .12);
export const quartz = () => plain('#eae7e0', .24);
export const glow = (color = '#ffe2b8', strength = 2.2) => shared(`glow|${color}|${strength}`, () => new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: strength, roughness: .6 }));
export const glass = (color = '#dfeaec', opacity = .16) => shared(`glass|${color}|${opacity}`, () => new THREE.MeshStandardMaterial({ color, transparent: true, opacity, roughness: .03, metalness: .1, envMapIntensity: 1.6, depthWrite: false }));
export const carPaint = (color: string) => shared(`car|${color}`, () => new THREE.MeshPhysicalMaterial({ color, roughness: .38, metalness: .35, clearcoat: 1, clearcoatRoughness: .06, envMapIntensity: 1.3 }));
