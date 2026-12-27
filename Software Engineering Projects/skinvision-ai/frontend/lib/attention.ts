import type { BoundingBox } from "./types";

const smooth = (t: number) => t * t * (3 - 2 * t);
const clamp = (v: number, min: number, max: number) => Math.min(Math.max(v, min), max);

/**
 * Samples the coarse attention grid at a point (0-1 in both directions).
 * Grid values sit at cell centers, and are eased between so the 7x7 cells
 * don't show up as squares.
 */
export function sampleAttention(grid: number[][], x: number, y: number): number {
  const rows = grid.length;
  const cols = grid[0].length;
  const gx = clamp(x * cols - 0.5, 0, cols - 1);
  const gy = clamp(y * rows - 0.5, 0, rows - 1);
  const x0 = Math.floor(gx);
  const y0 = Math.floor(gy);
  const x1 = Math.min(x0 + 1, cols - 1);
  const y1 = Math.min(y0 + 1, rows - 1);
  const tx = smooth(gx - x0);
  const ty = smooth(gy - y0);
  const top = grid[y0][x0] * (1 - tx) + grid[y0][x1] * tx;
  const bottom = grid[y1][x0] * (1 - tx) + grid[y1][x1] * tx;
  return top * (1 - ty) + bottom * ty;
}

/** Re-expresses a box given in whole-photo coordinates relative to `region`. */
export function toRegion(box: BoundingBox, region: BoundingBox): BoundingBox {
  return {
    x: (box.x - region.x) / region.width,
    y: (box.y - region.y) / region.height,
    width: box.width / region.width,
    height: box.height / region.height,
  };
}
