// Runs in the browser before anything is uploaded: checks the file and
// redraws it at a sensible size. Redrawing also drops the photo's metadata
// (GPS position, device, time), so none of that ever leaves the device.

export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const MAX_FILE_MB = 40;
export const MIN_SIDE = 256;
export const MAX_SIDE = 2048; // the backend scales down to this anyway

export class PhotoError extends Error {}

/** Returns why this file can't be used, or null if it looks fine. */
export function fileProblem(file: { name: string; type: string; size: number }): string | null {
  if (/\.hei[cf]$/i.test(file.name) || /hei[cf]/i.test(file.type)) {
    return "This is a HEIC photo, which browsers can't open. Export it as JPG, or use the camera here instead.";
  }
  if (!ACCEPTED_TYPES.includes(file.type)) return "Choose a JPG, PNG or WebP photo.";
  if (file.size > MAX_FILE_MB * 1024 * 1024) return `This file is over ${MAX_FILE_MB} MB. Choose a smaller one.`;
  return null;
}

export function fitWithin(width: number, height: number, maxSide: number) {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

export async function preparePhoto(file: File): Promise<File> {
  const problem = fileProblem(file);
  if (problem) throw new PhotoError(problem);

  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new PhotoError("This file couldn't be opened as a photo. It may be damaged.");
  }

  try {
    if (Math.min(bitmap.width, bitmap.height) < MIN_SIDE) {
      throw new PhotoError(`This photo is too small. Use one at least ${MIN_SIDE} pixels on its shorter side.`);
    }
    return await drawToFile(bitmap, bitmap.width, bitmap.height);
  } finally {
    bitmap.close();
  }
}

export async function drawToFile(source: CanvasImageSource, width: number, height: number): Promise<File> {
  const canvas = document.createElement("canvas");
  Object.assign(canvas, fitWithin(width, height, MAX_SIDE));
  const context = canvas.getContext("2d");
  if (!context) throw new PhotoError("This browser couldn't process the photo.");
  context.fillStyle = "#fff"; // transparent PNGs would otherwise turn black
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(source, 0, 0, canvas.width, canvas.height);

  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
  if (!blob) throw new PhotoError("This browser couldn't process the photo.");
  return new File([blob], "photo.jpg", { type: "image/jpeg" });
}
