import * as THREE from 'three';
import type { FurnitureKind } from '../../types/floorPlan';
import { FURNITURE_CATALOG } from '../../utils/staging';
import { Assembly, box, cushion, pillow, rod, smooth, soft, turned } from './shapes';
import { blackMetal, brass, carPaint, ceramic, chrome, fabric, glass, glow, oak, plain, quartz, walnut, wool, type ModelName } from './library';
/** Colours the first version of the app assigned; plans saved then get the current ones. */
const EARLIER: Partial<Record<FurnitureKind, string>> = { bed: '#aabd9b', sofa: '#7f9a87', table: '#b68c65', chair: '#ad9575', cabinet: '#6e8376', wardrobe: '#b19b7a', toilet: '#f4f3eb', basin: '#c4b49c', plant: '#658a59', car: '#576b7e' };
export const furnitureColor = (kind: FurnitureKind, color: string) => color === EARLIER[kind] ? FURNITURE_CATALOG[kind].color : color;
/** Undefined when the colour is the standard one, so scanned wood keeps its own. */
const tint = (kind: FurnitureKind, color: string) => color === FURNITURE_CATALOG[kind].color ? undefined : color;
const shade = (color: string, amount: number) => '#' + new THREE.Color(color).multiplyScalar(amount).getHexString();

function bed(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), frame = fabric('#a89c8b'), linen = fabric('#f3f0ea'), throwOver = wool(color);
  const base = h * .5, top = h * .98;
  for (const x of [-1, 1]) for (const z of [-1, 1]) a.add(walnut(), rod(.025, .1, .018), [x * (w / 2 - .1), .05, z * (d / 2 - .12)]);
  a.add(frame, soft(w, base - .1, d - .06, .035), [0, .1 + (base - .1) / 2, .03]);
  // Headboard in upright padded channels.
  const channels = Math.max(5, Math.round(w / .2)), width = w / channels, tall = h * 1.95;
  a.add(frame, soft(w + .02, tall - .06, .05, .02), [0, .06 + (tall - .06) / 2, -d / 2 + .025]);
  for (let i = 0; i < channels; i++) a.add(frame, soft(width - .004, tall - .12, .075, .035, 5), [-w / 2 + width * (i + .5), .1 + (tall - .12) / 2, -d / 2 + .075]);
  a.add(linen, soft(w - .06, top - base, d - .16, .07, 5), [0, (top + base) / 2, .05]);
  // Duvet: a soft slab that hangs over three sides, with folds.
  const length = d * .68, duvet = new THREE.BoxGeometry(w + .05, .1, length, 56, 3, 60), p = duvet.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), z = p.getZ(i), y = p.getY(i), side = Math.max(0, Math.abs(x) - (w / 2 - .07)) / .095, foot = Math.max(0, z - (length / 2 - .08)) / .08;
    const fold = .008 * Math.sin(x * 7 + z * 5) + .006 * Math.sin(z * 13 - x * 9) + .005 * Math.sin(x * 23 + 1.3 * Math.sin(z * 6));
    const drop = Math.max(side, foot) ** 2 * .17;
    p.setXYZ(i, x + Math.sign(x) * side * .012 * Math.sin(z * 17), y + fold * (y > 0 ? 1 : .5) - drop + (y > 0 ? .012 * Math.cos(x / w * Math.PI) : 0), z + foot * .012 * Math.sin(x * 15));
  }
  a.add(linen, smooth(duvet), [0, top + .035, d / 2 - length / 2 + .01]);
  a.add(linen, soft(w + .03, .055, .3, .026, 5), [0, top + .085, d / 2 - length + .17]);
  // Knitted throw across the foot.
  const cover = new THREE.BoxGeometry(w + .1, .03, d * .24, 48, 1, 16), q = cover.attributes.position;
  for (let i = 0; i < q.count; i++) {
    const x = q.getX(i), z = q.getZ(i), side = Math.max(0, Math.abs(x) - (w / 2 - .06)) / .11;
    q.setY(i, q.getY(i) + .007 * Math.sin(x * 9 + z * 11) - side ** 2 * .23);
  }
  a.add(throwOver, smooth(cover), [0, top + .115, d * .27]);
  const wide = Math.min(.72, w * .46);
  for (const s of w < 1.2 ? [0] : [-1, 1]) {
    a.add(linen, pillow(wide, .2, .46), [s * w * .245, top + .15, -d / 2 + .3], [-.95, 0, 0]);
    a.add(fabric(shade(color, .92)), pillow(wide * .86, .17, .4), [s * w * .235, top + .14, -d / 2 + .46], [-.8, s * .06, 0]);
  }
  return a.parts();
}
function sofa(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), cloth = fabric(color), arm = Math.min(.16, w * .1), seat = h * .5, inner = w - arm * 2;
  for (const x of [-1, 1]) for (const z of [-1, 1]) a.add(walnut(), rod(.022, .12, .014), [x * (w / 2 - .1), .06, z * (d / 2 - .1)]);
  a.add(cloth, soft(w - .02, seat - .26, d - .02, .03), [0, .12 + (seat - .26) / 2, 0]);
  a.add(cloth, soft(w, h * .82 - .12, .17, .06, 5), [0, .12 + (h * .82 - .12) / 2, -d / 2 + .085]);
  for (const s of [-1, 1]) a.add(cloth, soft(arm, h * .7 - .12, d - .01, .055, 5), [s * (w / 2 - arm / 2), .12 + (h * .7 - .12) / 2, 0]);
  const count = Math.max(1, Math.round(inner / .78)), cell = inner / count;
  for (let i = 0; i < count; i++) {
    const x = -inner / 2 + cell * (i + .5);
    a.add(cloth, cushion(cell - .008, .17, d - .2, .16), [x, seat - .06, .09]);
    a.add(cloth, cushion(cell - .015, .2, h * .47, .3, .007), [x, seat + h * .25, -d / 2 + .25], [Math.PI / 2 - .2, 0, 0]);
  }
  if (w > 1.4) {
    a.add(fabric('#b5694a'), pillow(.44, .17, .44), [-inner / 2 + .2, seat + .23, .03], [1.2, 0, .28]);
    a.add(wool('#ece5d8'), pillow(.42, .16, .42), [inner / 2 - .2, seat + .22, .02], [1.2, 0, -.25]);
    a.add(wool('#5d6a5c'), pillow(.36, .14, .36), [inner / 2 - .42, seat + .19, .1], [1.12, 0, -.12]);
  }
  return a.parts();
}
function table(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), wood = oak(tint('table', color));
  a.add(wood, soft(w, .035, d, .012), [0, h - .0175, 0]);
  a.add(wood, box(w - .3, .06, .02), [0, h - .065, d / 2 - .11]).add(wood, box(w - .3, .06, .02), [0, h - .065, -d / 2 + .11]);
  for (const x of [-1, 1]) for (const z of [-1, 1]) a.add(wood, rod(.028, h - .035, .016), [x * (w / 2 - .11), (h - .035) / 2, z * (d / 2 - .1)], [z * .05, 0, -x * .05]);
  if (h > .6 && w >= 1.2) a.add(ceramic('#efece4'), turned([[0, 0], [.06, 0], [.16, .06], [.165, .068], [.15, .06], [.05, .012], [0, .012]]), [0, h, 0]);
  return a.parts();
}
function chair(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), wood = walnut(), seat = Math.min(.46, h * .57), cloth = fabric(color);
  for (const x of [-1, 1]) {
    a.add(wood, rod(.017, seat, .012), [x * (w / 2 - .06), seat / 2, d / 2 - .07], [.06, 0, -x * .05]);
    a.add(wood, rod(.013, h, .013), [x * (w / 2 - .055), h / 2, -d / 2 + .055], [-.07, 0, 0]);
  }
  a.add(wood, soft(w - .06, .025, d - .08, .012), [0, seat - .02, 0]);
  a.add(cloth, cushion(w - .05, .06, d - .08, .25, 0), [0, seat + .02, .01]);
  // A curved back rest.
  const back = new RoundedBack(w - .04, h - seat - .16);
  a.add(cloth, back.geometry, [0, (h + seat + .1) / 2, -d / 2 + .05], [-.1, 0, 0]);
  return a.parts();
}
class RoundedBack {
  geometry: THREE.BufferGeometry;
  constructor(w: number, h: number) {
    const g = soft(w, h, .045, .02, 8).toNonIndexed(), p = g.attributes.position;
    for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) + .22 * (p.getX(i) / w) ** 2 * w);
    this.geometry = smooth(g);
  }
}
function handle(a: Assembly, x: number, y: number, z: number, length: number, upright = true) {
  a.add(brass(), rod(.005, length, .005, 10), [x, y, z + .025], upright ? [0, 0, 0] : [0, 0, Math.PI / 2]);
  for (const s of [-1, 1]) a.add(brass(), rod(.004, .025, .004, 8), [x + (upright ? 0 : s * length * .4), y + (upright ? s * length * .4 : 0), z + .0125], [Math.PI / 2, 0, 0]);
}
function kitchen(w: number, d: number, h: number, color: string, full: boolean) {
  const a = new Assembly(), front = plain(color, .5), units = Math.max(1, Math.round(w / .6)), cell = w / units, top = h - .035;
  a.add(plain('#2c2b29', .8), box(w - .02, .1, d - .1), [0, .05, -.03]);
  a.add(front, box(w, top - .1, d - .03), [0, .1 + (top - .1) / 2, -.015]);
  for (let i = 0; i < units; i++) {
    const x = -w / 2 + cell * (i + .5), drawers = i % 3 === 1;
    const rows = drawers ? [.5, .27, .23] : [1];
    let y = .105;
    for (const share of rows) {
      const tall = (top - .11) * share;
      a.add(front, soft(cell - .006, tall - .006, .02, .004, 1), [x, y + tall / 2, d / 2 - .02]);
      handle(a, drawers ? x : x + (i % 2 ? -1 : 1) * (cell / 2 - .05), drawers ? y + tall - .05 : y + tall - .16, d / 2 - .01, drawers ? .18 : .16, !drawers);
      y += tall;
    }
  }
  a.add(quartz(), soft(w + .02, .035, d + .025, .006, 2), [0, h - .0175, .008]);
  if (full) a.add(quartz(), box(w + .02, .5, .015), [0, h + .25, -d / 2 + .008]);
  if (w >= 1.4) {
    const x = -w / 2 + Math.min(.55, w * .28);
    a.add(chrome(), box(.52, .006, .4), [x, h + .002, .02]).add(plain('#8f9598', .3, .9), box(.46, .004, .34), [x, h + .0045, .02]);
    a.add(chrome(), rod(.012, .28), [x, h + .14, -d / 2 + .1]).add(chrome(), new THREE.TorusGeometry(.07, .011, 10, 24, Math.PI), [x, h + .28, -d / 2 + .17], [0, Math.PI / 2, 0]);
    const hob = w / 2 - Math.min(.5, w * .26);
    a.add(plain('#121315', .08), soft(.56, .008, .48, .003, 1), [hob, h + .004, .01]);
    for (const [u, v, r] of [[-.13, -.1, .085], [.13, -.1, .07], [-.13, .11, .07], [.13, .11, .095]]) a.add(plain('#5a5d61', .4), new THREE.TorusGeometry(r, .0016, 6, 40), [hob + u, h + .009, .01 + v], [Math.PI / 2, 0, 0]);
    // Lived-in: a board leaning on the wall and a bowl.
    if (w > 2) a.add(oak(), soft(.26, .38, .018, .008), [0, h + .19, -d / 2 + .07], [-.12, 0, 0]).add(ceramic('#dcd5c7'), turned([[0, 0], [.05, 0], [.11, .07], [.105, .07], [.045, .01], [0, .01]]), [.27, h, -.1]);
  }
  return a.parts();
}
function wardrobe(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), wood = oak(tint('wardrobe', color)), doors = Math.max(2, Math.round(w / .5)), cell = (w - .04) / doors;
  a.add(plain('#2c2b29', .8), box(w - .04, .07, d - .06), [0, .035, -.02]);
  a.add(wood, box(w, h - .07, d - .03), [0, .07 + (h - .07) / 2, -.015], [0, 0, 0], 1);
  for (let i = 0; i < doors; i++) {
    const x = -w / 2 + .02 + cell * (i + .5);
    a.add(wood, soft(cell - .006, h - .12, .022, .004, 1), [x, .09 + (h - .12) / 2, d / 2 - .012], [0, 0, 0], 1);
    handle(a, x + (i % 2 ? -1 : 1) * (cell / 2 - .045), h * .48, d / 2, .3);
  }
  return a.parts();
}
/** A rounded D seen from above, the outline of a toilet seat. */
function seatShape(w: number, d: number, inset = 0) {
  const r = w / 2 - inset, s = new THREE.Shape(), back = -d / 2 + inset, front = d / 2 - inset;
  s.moveTo(-r, back); s.lineTo(r, back); s.lineTo(r, front - r); s.absellipse(0, front - r, r, r, 0, Math.PI, false, 0); s.lineTo(-r, back);
  return s;
}
function toilet(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), white = ceramic(color), rim = h * .51, width = Math.min(w, .38), bowl = d * .74, flat: [number, number, number] = [Math.PI / 2, 0, 0];
  const body = new THREE.ExtrudeGeometry(seatShape(width, bowl), { depth: rim - .03, bevelEnabled: false, curveSegments: 28 }).toNonIndexed(), p = body.attributes.position;
  for (let i = 0; i < p.count; i++) { const t = p.getZ(i) / (rim - .03), pinch = 1 - .34 * t ** 1.4; p.setX(i, p.getX(i) * pinch); p.setY(i, (p.getY(i) + bowl / 2) * (1 - .24 * t ** 1.3) - bowl / 2); }
  a.add(white, smooth(body), [0, rim - .03, d / 2 - bowl / 2], flat);
  a.add(white, new THREE.ExtrudeGeometry(seatShape(width, bowl), { depth: .018, bevelSize: .006, bevelThickness: .006, bevelSegments: 3, curveSegments: 28 }), [0, rim - .005, d / 2 - bowl / 2], flat);
  a.add(white, new THREE.ExtrudeGeometry(seatShape(width, bowl - .02, .004), { depth: .016, bevelSize: .007, bevelThickness: .007, bevelSegments: 4, curveSegments: 28 }), [0, rim + .025, d / 2 - bowl / 2], flat);
  a.add(white, soft(width + .02, h - rim * .55, d - bowl + .015, .025, 4), [0, rim * .55 + (h - rim * .55) / 2, -d / 2 + (d - bowl) / 2]);
  a.add(white, soft(width + .035, .025, d - bowl + .03, .01, 3), [0, h, -d / 2 + (d - bowl) / 2 + .005]);
  a.add(chrome(), rod(.022, .008), [0, h + .015, -d / 2 + (d - bowl) / 2]);
  return a.parts();
}
function basin(w: number, d: number, h: number, color: string, full: boolean) {
  const a = new Assembly(), wood = walnut(tint('basin', color)), top = h - .12, r = Math.min(w, d) * .4;
  a.add(wood, box(w, top - .28, d - .03), [0, .25 + (top - .28) / 2, -.015], [0, 0, 0], 0);
  for (const s of [0, 1]) { a.add(wood, soft(w - .008, (top - .28) / 2 - .008, .02, .004, 1), [0, .25 + (top - .28) * (.25 + s * .5), d / 2 - .015], [0, 0, 0], 0); handle(a, 0, .25 + (top - .28) * (.42 + s * .5), d / 2 - .005, w * .3, false); }
  a.add(quartz(), soft(w + .02, .03, d + .015, .006, 2), [0, top - .015, 0]);
  a.add(ceramic(), turned([[0, .02], [r * .5, .02], [r * .86, .06], [r * .98, .12], [r, .125], [r * .96, .118], [r * .8, .045], [r * .5, 0], [0, 0]].map(([x, y]) => [x, y]) as [number, number][]), [0, top, .03]);
  a.add(chrome(), rod(.011, .24), [0, top + .12, -d / 2 + .06]).add(chrome(), rod(.009, .12), [0, top + .235, -d / 2 + .115], [Math.PI / 2, 0, 0]);
  if (full) {
    a.add(blackMetal(), rod(Math.min(.32, w * .46), .018, Math.min(.32, w * .46), 56), [0, 1.52, -d / 2 + .012], [Math.PI / 2, 0, 0]);
    a.add(plain('#c9d4d6', .08, .35), rod(Math.min(.305, w * .44), .02, Math.min(.305, w * .44), 56), [0, 1.52, -d / 2 + .014], [Math.PI / 2, 0, 0]);
  }
  return a.parts();
}
function car(w: number, d: number, h: number, color: string) {
  const a = new Assembly(), paint = carPaint(color), dark = plain('#15171a', .7), windows = plain('#10151a', .06, .4), wheel = h * .235, axle = d * .31;
  // Side profile: x runs from the tail (-) to the nose (+).
  const L = d / 2, sill = h * .15, belt = h * .6, body = new THREE.Shape();
  body.moveTo(-L * .97, h * .22); body.lineTo(-axle - wheel * 1.16, sill); body.absarc(-axle, wheel, wheel * 1.17, Math.PI * 1.02, 0, true); body.lineTo(axle - wheel * 1.17, sill);
  body.absarc(axle, wheel, wheel * 1.17, Math.PI, -.02, true); body.lineTo(L * .95, sill * 1.1);
  body.quadraticCurveTo(L * 1.01, h * .24, L * .99, h * .42); body.quadraticCurveTo(L * .96, h * .5, L * .8, h * .54); body.quadraticCurveTo(L * .58, h * .59, L * .42, h * .625);
  body.lineTo(-L * .72, belt * 1.08); body.quadraticCurveTo(-L * .95, belt * 1.06, -L * .985, h * .5); body.quadraticCurveTo(-L * 1.01, h * .35, -L * .97, h * .22);
  const side: [number, number, number] = [0, -Math.PI / 2, 0], wide = w * .5 - .05;
  const extrude = (shape: THREE.Shape, half: number, bevel: number, lean = 0) => {
    const g = new THREE.ExtrudeGeometry(shape, { depth: half * 2, bevelSize: bevel, bevelThickness: bevel, bevelOffset: -bevel, bevelSegments: 5, curveSegments: 18 }).toNonIndexed(), p = g.attributes.position;
    g.translate(0, 0, -half);
    for (let i = 0; i < p.count; i++) p.setZ(i, p.getZ(i) * (1 - lean * Math.max(0, (p.getY(i) - belt) / (h - belt)) - .1 * Math.max(0, Math.abs(p.getX(i)) / L - .62)));
    g.computeVertexNormals();
    return g;
  };
  a.add(paint, extrude(body, wide, .05), [0, 0, 0], side);
  const cabin = (top: number, front: number, back: number) => { const s = new THREE.Shape(); s.moveTo(-L * .7 - back, belt); s.quadraticCurveTo(-L * .56, h * .86, -L * .38, top); s.quadraticCurveTo(-L * .1, top + h * .03, L * .1, top - .005); s.quadraticCurveTo(L * .26, h * .86, L * .46 + front, belt); s.closePath(); return s; };
  a.add(windows, extrude(cabin(h * .965, 0, 0), wide - .04, .03, .2), [0, 0, 0], side);
  // Roof skin and pillars in body colour.
  const roof = new THREE.Shape(); roof.moveTo(-L * .47, h * .915); roof.quadraticCurveTo(-L * .4, h * .965, -L * .36, h * .972); roof.quadraticCurveTo(-L * .1, h * 1.0, L * .09, h * .968); roof.lineTo(L * .15, h * .925); roof.quadraticCurveTo(-L * .1, h * .96, -L * .47, h * .915);
  a.add(paint, extrude(roof, wide - .025, .008, .2), [0, 0, 0], side);
  for (const s of [-1, 1]) {
    a.add(paint, box(.02, h * .36, .07), [s * (wide - .075), h * .77, L * .02], [0, 0, s * .2]);
    a.add(paint, soft(.16, .1, .1, .035, 4), [s * (w / 2 + .02), h * .64, L * .33]);
    a.add(glow('#fff7e8', .9), soft(.34, .07, .05, .02, 3), [s * w * .3, h * .455, L * .955], [0, s * .32, 0]);
    a.add(plain('#8e1f1c', .2), soft(.36, .08, .05, .02, 3), [s * w * .3, h * .5, -L * .95], [0, s * -.28, 0]);
    a.add(chrome(), soft(.014, .02, .15, .006), [s * (w / 2 - .003), h * .55, -L * .05]).add(chrome(), soft(.014, .02, .15, .006), [s * (w / 2 - .003), h * .55, -L * .42]);
    for (const z of [-1, 1]) {
      const at: [number, number, number] = [s * (w / 2 - .115), wheel, z * axle];
      a.add(dark, new THREE.TorusGeometry(wheel - .06, .062, 14, 44), at, [0, Math.PI / 2, 0]).add(dark, rod(wheel - .05, .17, wheel - .05, 36), at, [0, 0, Math.PI / 2]);
      a.add(chrome(), rod(wheel * .66, .012, wheel * .66, 36), [at[0] + s * .08, wheel, at[2]], [0, 0, Math.PI / 2]);
      for (let i = 0; i < 5; i++) a.add(plain('#9a9ea3', .3, .9), box(.02, wheel * 1.2, .035), [at[0] + s * .092, wheel, at[2]], [i * Math.PI / 5, 0, 0]);
    }
  }
  a.add(dark, soft(w * .56, .13, .03, .012), [0, h * .3, L * .985]).add(plain('#eceae4', .5), box(.46, .1, .012), [0, h * .36, -L * .99]);
  a.add(dark, box(w * .7, .06, d * .9), [0, h * .15, 0]);
  return a.parts();
}
/** Objects shown with a scanned model rather than one built here. */
export function scannedModel(kind: FurnitureKind, width: number, height: number): ModelName | null {
  return kind === 'plant' ? 'plant' : kind === 'chair' && width >= .7 ? 'armchair' : kind === 'table' && height < .55 ? 'coffee-table' : null;
}
/** `full` is false in cutaway views, where parts above the cut would float. */
export function buildFurniture(kind: FurnitureKind, w: number, d: number, h: number, color: string, full: boolean) {
  switch (kind) {
    case 'bed': return bed(w, d, h, color);
    case 'sofa': return sofa(w, d, h, color);
    case 'chair': return chair(w, d, h, color);
    case 'cabinet': return kitchen(w, d, h, color, full);
    case 'wardrobe': return wardrobe(w, d, h, color);
    case 'toilet': return toilet(w, d, h, color);
    case 'basin': return basin(w, d, h, color, full);
    case 'car': return car(w, d, h, color);
    default: return table(w, d, h, color);
  }
}
export function rug(w: number, d: number, color: string) { return new Assembly().add(wool(color), soft(w, .016, d, .008, 2), [0, .008, 0]).parts(); }
export function nightstand() {
  const a = new Assembly(), wood = walnut();
  a.add(wood, soft(.42, .3, .38, .01), [0, .32, 0], [0, 0, 0], 0).add(wood, soft(.4, .13, .015, .004), [0, .39, .19], [0, 0, 0], 0).add(wood, soft(.4, .13, .015, .004), [0, .25, .19], [0, 0, 0], 0);
  handle(a, 0, .39, .195, .1, false); handle(a, 0, .25, .195, .1, false);
  for (const x of [-1, 1]) for (const z of [-1, 1]) a.add(blackMetal(), rod(.009, .17), [x * .17, .085, z * .15]);
  a.add(ceramic('#cfc6b6'), turned([[0, 0], [.05, 0], [.075, .05], [.07, .12], [.025, .18], [.012, .2], [0, .2]]), [0, .47, -.02]);
  a.add(glow('#ffe6c2', 1.5), new THREE.CylinderGeometry(.085, .125, .17, 36, 1, true), [0, .74, -.02]);
  return a.parts();
}
/** A pleated curtain, hanging from y = 0 downwards. */
export function curtain(width: number, drop: number, color: string) {
  const g = new THREE.PlaneGeometry(width, drop, 70, 10), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) { const x = p.getX(i) / width, y = p.getY(i) / drop; p.setZ(i, Math.sin(x * Math.PI * 2 * Math.round(width / .11)) * (.028 + .012 * (.5 - y)) + .008 * Math.sin(x * 31 + y * 3)); }
  g.computeVertexNormals();
  const cloth = new THREE.MeshStandardMaterial().copy(fabric(color) as THREE.MeshStandardMaterial); cloth.side = THREE.DoubleSide;
  return { geometry: metricUV2(g), material: cloth, offset: -drop / 2 };
}
const metricUV2 = (g: THREE.PlaneGeometry) => { const uv = g.attributes.uv, { width, height } = g.parameters; for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * width, uv.getY(i) * height); return g; };
export const windowGlass = () => glass();
