"use client";

import { useEffect, useRef } from "react";
import { sampleAttention, toRegion } from "@/lib/attention";
import type { BoundingBox, Detection } from "@/lib/types";

const CANVAS_SIZE = 320; // stretched to fit; the mask is smooth anyway
const EDGE = 0.45; // attention level where the colored outline is drawn

interface PhotoViewProps {
  imageUrl: string;
  /** Width divided by height of the full photo. */
  photoAspect: number;
  region: BoundingBox;
  attention: number[][] | null;
  color: [number, number, number];
  detections: Detection[];
  alt: string;
}

/** The part of the photo the models saw, dimmed except where the selected
 * finding's evidence came from. */
export function PhotoView({ imageUrl, photoAspect, region, attention, color, detections, alt }: PhotoViewProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const context = canvasRef.current?.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);
    if (!attention) return;

    const pixels = context.createImageData(CANVAS_SIZE, CANVAS_SIZE);
    const at = (x: number, y: number) => sampleAttention(attention, (x + 0.5) / CANVAS_SIZE, (y + 0.5) / CANVAS_SIZE);
    for (let y = 0; y < CANVAS_SIZE; y++) {
      for (let x = 0; x < CANVAS_SIZE; x++) {
        const value = at(x, y);
        const dim = Math.min(Math.max((EDGE - value) / 0.2, 0), 1) * 0.72;
        // Dividing by the slope turns the difference into pixels, so the
        // outline is equally thin where the attention falls off slowly.
        const slope = Math.hypot(at(x + 1, y) - value, at(x, y + 1) - value) + 1e-4;
        const edge = Math.min(1, Math.max(0, 1.8 - Math.abs(value - EDGE) / slope));
        const i = (y * CANVAS_SIZE + x) * 4;
        // Ink (22, 32, 28) for the dimming, blended towards the group color at the edge.
        pixels.data[i] = 22 + (color[0] - 22) * edge;
        pixels.data[i + 1] = 32 + (color[1] - 32) * edge;
        pixels.data[i + 2] = 28 + (color[2] - 28) * edge;
        pixels.data[i + 3] = Math.max(dim, edge) * 255;
      }
    }
    context.putImageData(pixels, 0, 0);
  }, [attention, color]);

  const aspect = (photoAspect * region.width) / region.height;

  return (
    <div
      className="relative mx-auto overflow-hidden rounded-3xl bg-wash"
      style={{ aspectRatio: aspect, width: `min(100%, calc(var(--photo-height) * ${aspect}))` }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- object URL */}
      <img
        src={imageUrl}
        alt={alt}
        className="absolute max-w-none"
        style={{
          width: `${100 / region.width}%`,
          height: `${100 / region.height}%`,
          left: `${(-region.x / region.width) * 100}%`,
          top: `${(-region.y / region.height) * 100}%`,
        }}
      />
      <canvas ref={canvasRef} width={CANVAS_SIZE} height={CANVAS_SIZE} aria-hidden className="absolute inset-0 size-full" />
      {detections.map((detection) => {
        const box = toRegion(detection.bbox, region);
        return (
          <span
            key={detection.id}
            title={detection.class}
            className="absolute rounded-sm border-2 border-white outline-2 outline-ink"
            style={{
              left: `${box.x * 100}%`,
              top: `${box.y * 100}%`,
              width: `${box.width * 100}%`,
              height: `${box.height * 100}%`,
            }}
          />
        );
      })}
    </div>
  );
}
