"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { AnalyzeResponse } from "./types";

export interface Photo {
  file: File;
  url: string;
  width: number;
  height: number;
}

/** What the visitor chose on the landing page, for /analyze to carry out. */
export type Intent = { kind: "camera" } | { kind: "file"; file: File };

interface AnalysisState {
  photo: Photo | null;
  result: AnalyzeResponse | null;
  setPhoto: (file: File) => Promise<void>;
  setResult: (result: AnalyzeResponse | null) => void;
  setIntent: (intent: Intent) => void;
  /** Returns the intent once, then forgets it. */
  takeIntent: () => Intent | null;
  reset: () => void;
}

const AnalysisContext = createContext<AnalysisState | null>(null);

// Deliberately no localStorage/sessionStorage/cookies here. PRD
// section 2.1 requires "storing no uploaded images by default" — the
// object URL and result exist only in memory for this tab and vanish
// on refresh or reset.
export function AnalysisProvider({ children }: { children: React.ReactNode }) {
  const [photo, setPhotoState] = useState<Photo | null>(null);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const intent = useRef<Intent | null>(null);

  useEffect(() => {
    if (!photo) return;
    return () => URL.revokeObjectURL(photo.url);
  }, [photo]);

  const setPhoto = useCallback(async (file: File) => {
    const { width, height } = await readSize(file);
    setPhotoState({ file, url: URL.createObjectURL(file), width, height });
    setResult(null);
  }, []);

  const setIntent = useCallback((next: Intent) => {
    intent.current = next;
  }, []);

  const takeIntent = useCallback(() => {
    const current = intent.current;
    intent.current = null;
    return current;
  }, []);

  const reset = useCallback(() => {
    setPhotoState(null);
    setResult(null);
  }, []);

  const value = useMemo(
    () => ({ photo, result, setPhoto, setResult, setIntent, takeIntent, reset }),
    [photo, result, setPhoto, setIntent, takeIntent, reset]
  );

  return <AnalysisContext.Provider value={value}>{children}</AnalysisContext.Provider>;
}

async function readSize(file: File) {
  const bitmap = await createImageBitmap(file);
  const size = { width: bitmap.width, height: bitmap.height };
  bitmap.close();
  return size;
}

export function useAnalysis(): AnalysisState {
  const ctx = useContext(AnalysisContext);
  if (!ctx) throw new Error("useAnalysis must be used within AnalysisProvider");
  return ctx;
}
