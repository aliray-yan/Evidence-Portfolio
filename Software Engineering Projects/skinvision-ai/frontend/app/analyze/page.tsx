"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { DragEvent } from "react";
import { useRouter } from "next/navigation";
import { Camera as CameraIcon, UploadSimple, WarningCircle } from "@phosphor-icons/react";
import { Camera } from "@/components/upload/camera";
import { PhotoChecks } from "@/components/upload/photo-checks";
import { Button } from "@/components/ui/button";
import { useAnalysis } from "@/lib/analysis-store";
import { analyzeImage, ApiError, getServiceStatus, type ServiceStatus } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ACCEPTED_TYPES, PhotoError, preparePhoto } from "@/lib/prepare-photo";
import type { ImageQuality } from "@/lib/types";

/** Asks again every few seconds until the service is up. */
function useServiceStatus() {
  const [status, setStatus] = useState<ServiceStatus | null>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function check() {
      const next = await getServiceStatus();
      if (stopped) return;
      setStatus(next);
      if (next !== "ready") timer = setTimeout(check, 4000);
    }
    check();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  return status;
}

export default function AnalyzePage() {
  const router = useRouter();
  const { photo, setPhoto, setResult, takeIntent, reset } = useAnalysis();
  const serviceStatus = useServiceStatus();
  const [error, setError] = useState<string | null>(null);
  const [quality, setQuality] = useState<ImageQuality | null>(null);
  const [isCameraOpen, setIsCameraOpen] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isPreparing, setIsPreparing] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const request = useRef<AbortController | null>(null);

  const choose = useCallback(
    async (file: File) => {
      setIsCameraOpen(false);
      setQuality(null);
      setError(null);
      // Until the new photo is in place, "Analyze" would send the old one.
      setIsPreparing(true);
      try {
        await setPhoto(await preparePhoto(file));
      } catch (err) {
        setError(err instanceof PhotoError ? err.message : "This photo couldn't be opened.");
      }
      setIsPreparing(false);
    },
    [setPhoto]
  );

  const openCamera = useCallback(() => {
    setError(null);
    setQuality(null);
    setIsCameraOpen(true);
  }, []);

  // Carry on with what the visitor picked on the landing page.
  useEffect(() => {
    const intent = takeIntent();
    if (!intent) return;
    queueMicrotask(() => (intent.kind === "camera" ? openCamera() : choose(intent.file)));
  }, [takeIntent, openCamera, choose]);

  useEffect(() => () => request.current?.abort(), []);

  async function analyze() {
    if (!photo) return;
    const controller = new AbortController();
    request.current = controller;
    setIsAnalyzing(true);
    setError(null);
    setQuality(null);
    try {
      const response = await analyzeImage(photo.file, controller.signal);
      if (response.quality.usable) {
        setResult(response);
        router.push("/results");
        return; // stay in the analyzing state until the page changes
      }
      setQuality(response.quality);
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    }
    setIsAnalyzing(false);
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !isAnalyzing && !isPreparing) choose(file);
  }

  return (
    <div className="mx-auto max-w-7xl px-4 pt-8 pb-20 sm:px-8 lg:pt-12">
      <h1 className="type-wide text-3xl sm:text-5xl">Check a photo</h1>

      {serviceStatus && serviceStatus !== "ready" && (
        <p role="status" className="mt-5 flex items-start gap-3 rounded-3xl bg-yellow px-5 py-4">
          <WarningCircle size={22} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
          {serviceStatus === "starting"
            ? "The models are still loading. You can pick your photo now; the first check may take a few extra seconds."
            : "The analysis service isn't responding. You can pick your photo now; this page will keep trying to connect."}
        </p>
      )}

      <div className="mt-8 grid gap-10 lg:grid-cols-[1.5fr_1fr] lg:gap-14">
        <div>
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            className={cn(
              "relative h-[min(34rem,68svh)] overflow-hidden rounded-[2rem] transition-colors duration-200",
              photo ? "bg-wash" : "bg-green",
              isDragging && "bg-yellow"
            )}
          >
            {isCameraOpen ? (
              <Camera
                onCapture={choose}
                onCancel={() => setIsCameraOpen(false)}
                onError={(message) => {
                  setIsCameraOpen(false);
                  setError(message);
                }}
              />
            ) : photo ? (
              <>
                {/* eslint-disable-next-line @next/next/no-img-element -- object URL, not an optimizable remote asset */}
                <img src={photo.url} alt="The photo you chose" className="size-full object-contain" />
                {isAnalyzing && (
                  <div aria-hidden className="absolute inset-0 bg-ink/45">
                    <div className="animate-sweep absolute inset-x-0 h-1 bg-green" />
                  </div>
                )}
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-6 p-6 text-center">
                <p className="type-wide max-w-[18ch] text-2xl sm:text-3xl">
                  {isDragging ? "Drop it here" : "Choose a photo, or drop one here"}
                </p>
                <div className="flex flex-wrap justify-center gap-3">
                  <Button onClick={() => inputRef.current?.click()}>
                    <UploadSimple size={20} weight="bold" aria-hidden /> Choose a photo
                  </Button>
                  <Button variant="outline" onClick={openCamera}>
                    <CameraIcon size={20} weight="bold" aria-hidden /> Use the camera
                  </Button>
                </div>
                <p className="text-sm">JPG, PNG or WebP. It is never saved.</p>
              </div>
            )}
          </div>

          {error && (
            <p role="alert" className="mt-4 flex items-start gap-3 rounded-3xl bg-alert-wash px-5 py-4 text-alert">
              <WarningCircle size={22} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
              {error}
            </p>
          )}

          {photo && !isCameraOpen && (
            <div className="mt-5 flex flex-wrap items-center gap-3">
              {isAnalyzing ? (
                <>
                  <p role="status" className="mr-2 font-semibold">
                    Checking the photo, then scoring eight concerns…
                  </p>
                  <Button
                    variant="outline"
                    onClick={() => {
                      request.current?.abort();
                      setIsAnalyzing(false);
                    }}
                  >
                    Cancel
                  </Button>
                </>
              ) : (
                <>
                  {!quality && (
                    <Button onClick={analyze} disabled={isPreparing}>
                      Analyze this photo
                    </Button>
                  )}
                  <Button variant={quality ? "primary" : "outline"} onClick={() => inputRef.current?.click()}>
                    Choose another
                  </Button>
                  <Button variant="outline" onClick={openCamera}>
                    <CameraIcon size={20} weight="bold" aria-hidden /> Use the camera
                  </Button>
                  <Button
                    variant="quiet"
                    onClick={() => {
                      reset();
                      setQuality(null);
                      setError(null);
                    }}
                  >
                    Remove
                  </Button>
                </>
              )}
            </div>
          )}
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPTED_TYPES.join(",")}
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) choose(file);
              e.target.value = "";
            }}
          />
        </div>

        <PhotoChecks quality={quality} />
      </div>
    </div>
  );
}
