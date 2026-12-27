// Runs on Node's built-in test runner, which strips the TypeScript types.
import assert from "node:assert/strict";
import { test } from "node:test";
import { sampleAttention, toRegion } from "../lib/attention.ts";
import { FAMILIES, familyOf } from "../lib/concerns.ts";
import { fileProblem, fitWithin } from "../lib/prepare-photo.ts";

const jpeg = { name: "me.jpg", type: "image/jpeg", size: 1000 };

test("attention is exact at cell centers and stays in range between them", () => {
  const grid = [
    [0, 1],
    [0.5, 0.25],
  ];
  assert.equal(sampleAttention(grid, 0.25, 0.25), 0);
  assert.equal(sampleAttention(grid, 0.75, 0.25), 1);
  assert.equal(sampleAttention(grid, 0.25, 0.75), 0.5);
  for (const x of [0, 0.1, 0.5, 0.99, 1]) {
    for (const y of [0, 0.4, 1]) {
      const value = sampleAttention(grid, x, y);
      assert.ok(value >= 0 && value <= 1);
    }
  }
});

test("boxes are placed relative to the analyzed region", () => {
  const box = toRegion({ x: 0.5, y: 0.5, width: 0.1, height: 0.2 }, { x: 0.25, y: 0, width: 0.5, height: 1 });
  assert.deepEqual(box, { x: 0.5, y: 0.5, width: 0.2, height: 0.2 });
});

test("every concern belongs to exactly one color group", () => {
  const labels = FAMILIES.flatMap((family) => family.labels);
  assert.equal(labels.length, 9);
  assert.equal(new Set(labels).size, 9);
  assert.equal(familyOf("wrinkles").name, "Texture");
});

test("files that can't work are explained before uploading", () => {
  assert.equal(fileProblem(jpeg), null);
  assert.match(fileProblem({ ...jpeg, name: "IMG_1.HEIC", type: "" }), /HEIC/);
  assert.match(fileProblem({ ...jpeg, type: "application/pdf" }), /JPG, PNG or WebP/);
  assert.match(fileProblem({ ...jpeg, size: 41 * 1024 * 1024 }), /40 MB/);
});

test("large photos shrink and small ones are left alone", () => {
  assert.deepEqual(fitWithin(4000, 3000, 2048), { width: 2048, height: 1536 });
  assert.deepEqual(fitWithin(800, 600, 2048), { width: 800, height: 600 });
});
