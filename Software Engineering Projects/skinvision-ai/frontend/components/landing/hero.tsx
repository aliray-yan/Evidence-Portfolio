"use client";

import { useRef } from "react";
import { useRouter } from "next/navigation";
import { Camera, UploadSimple } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { ACCEPTED_TYPES } from "@/lib/prepare-photo";
import { useAnalysis } from "@/lib/analysis-store";
import { ColorQuad } from "./color-quad";

export function Hero() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const { setIntent } = useAnalysis();

  return (
    <section className="bg-green">
      <div className="mx-auto grid max-w-7xl items-center gap-12 px-4 py-12 sm:px-8 sm:py-16 lg:min-h-[calc(100svh-3.5rem)] lg:grid-cols-[1.1fr_1fr] lg:gap-16">
        <div>
          <h1 className="type-wide text-[2.6rem] leading-[1.02] sm:text-6xl xl:text-7xl">
            One photo, checked for eight skin concerns
          </h1>
          <p className="mt-6 max-w-[46ch] text-lg leading-relaxed sm:text-xl">
            See what the model picked out, where on your face it looked, and how strong the signal
            was. It gives general information, not a medical diagnosis.
          </p>
          <div className="mt-9 flex flex-wrap items-center gap-3">
            <Button onClick={() => inputRef.current?.click()}>
              <UploadSimple size={20} weight="bold" aria-hidden /> Choose a photo
            </Button>
            <Button
              variant="outline"
              onClick={() => {
                setIntent({ kind: "camera" });
                router.push("/analyze");
              }}
            >
              <Camera size={20} weight="bold" aria-hidden /> Use the camera
            </Button>
          </div>
          <p className="mt-5 text-sm">Your photo is analyzed in memory and never saved.</p>
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPTED_TYPES.join(",")}
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              setIntent({ kind: "file", file });
              router.push("/analyze");
            }}
          />
        </div>
        <ColorQuad />
      </div>
    </section>
  );
}
