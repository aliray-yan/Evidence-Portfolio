import type { AnalyzeResponse } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TIMEOUT_MS = 60_000;

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

export type ServiceStatus = "ready" | "starting" | "offline";

export async function getServiceStatus(): Promise<ServiceStatus> {
  try {
    const response = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) return "offline";
    return (await response.json()).ready === false ? "starting" : "ready";
  } catch {
    return "offline";
  }
}

/** Rejects with an AbortError if `signal` is aborted, otherwise with an ApiError. */
export async function analyzeImage(file: File, signal: AbortSignal): Promise<AnalyzeResponse> {
  const formData = new FormData();
  formData.append("image", file);

  let response: Response;
  try {
    response = await fetch(`${API_URL}/analyze`, {
      method: "POST",
      body: formData,
      signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
    });
  } catch (error) {
    if (signal.aborted) throw error;
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new ApiError(0, "The analysis took too long. Try again in a moment.");
    }
    throw new ApiError(0, "Couldn't reach the analysis service. Check your connection, then try again.");
  }

  if (!response.ok) {
    let message = "Something went wrong while analyzing your photo. Try again.";
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") message = body.detail;
      else if (typeof body?.message === "string") message = body.message;
    } catch {
      // response wasn't JSON — keep the default message rather than surfacing raw text
    }
    throw new ApiError(response.status, message);
  }

  return (await response.json()) as AnalyzeResponse;
}
