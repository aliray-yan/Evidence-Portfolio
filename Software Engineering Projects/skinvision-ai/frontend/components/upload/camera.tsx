"use client";

import { useEffect, useRef, useState } from "react";
import { Camera as CameraIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { drawToFile } from "@/lib/prepare-photo";

function explain(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") {
    return "Camera access is blocked. Allow it in your browser's site settings, or choose a photo instead.";
  }
  if (name === "NotFoundError") return "No camera was found on this device. Choose a photo instead.";
  if (name === "NotReadableError") return "Another app is using the camera. Close it and try again.";
  return "The camera couldn't be started. Choose a photo instead.";
}

interface CameraProps {
  onCapture: (file: File) => void;
  onCancel: () => void;
  onError: (message: string) => void;
}

export function Camera({ onCapture, onCancel, onError }: CameraProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [isLive, setIsLive] = useState(false);
  const onErrorRef = useRef(onError);

  useEffect(() => {
    onErrorRef.current = onError;
  }, [onError]);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let cancelled = false;

    async function start() {
      try {
        if (!navigator.mediaDevices) throw new Error("unsupported or not a secure page");
        const opened = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "user", width: { ideal: 1920 }, height: { ideal: 1080 } },
        });
        if (cancelled) {
          opened.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = opened;
        if (videoRef.current) videoRef.current.srcObject = opened;
      } catch (error) {
        if (!cancelled) onErrorRef.current(explain(error));
      }
    }

    start();
    return () => {
      cancelled = true;
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function capture() {
    const video = videoRef.current;
    if (!video) return;
    try {
      onCapture(await drawToFile(video, video.videoWidth, video.videoHeight));
    } catch {
      onError("The photo couldn't be captured. Try again, or choose a photo instead.");
    }
  }

  return (
    <div className="on-ink relative flex h-full flex-col bg-ink text-white">
      <div className="relative min-h-0 grow">
        {/* Mirrored like a mirror; the captured photo is not. */}
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          onPlaying={() => setIsLive(true)}
          className="absolute inset-0 size-full -scale-x-100 object-contain"
        />
        <div aria-hidden className="absolute inset-0 flex items-center justify-center overflow-hidden">
          <div className="aspect-[3/4] h-[78%] rounded-[50%] border-4 border-green" />
        </div>
      </div>
      <p className="px-4 pt-4 text-center" role="status">
        {isLive ? "Fill the oval with your face, then hold still." : "Starting the camera…"}
      </p>
      <div className="flex flex-wrap items-center justify-center gap-3 p-4">
        <Button className="bg-white text-ink hover:bg-green" disabled={!isLive} onClick={capture}>
          <CameraIcon size={20} weight="bold" aria-hidden /> Take photo
        </Button>
        <Button variant="quiet" className="text-white decoration-white/50 hover:decoration-white" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
