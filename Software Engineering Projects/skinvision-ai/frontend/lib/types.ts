export type ConcernLabel =
  | "acne"
  | "blackheads"
  | "whiteheads"
  | "visible_pores"
  | "redness"
  | "dark_spots"
  | "pigmentation"
  | "wrinkles"
  | "acne_scars";

export type ConfidenceLevel = "high" | "medium" | "low";
export type ConcernStatus = "detected" | "possible" | "not_detected";
// Deliberately a plain string, not a fixed union: detector class names
// come from whatever the currently-loaded YOLO checkpoint was trained
// with (e.g. "blackheads", "dark spot" — not the earlier placeholder
// set of "comedone"/"papule"/etc). A fixed union here would need to
// change every time the backend team trains a new detector on a
// differently-labeled dataset. See components/results/photo-view.tsx
// for how names are turned into labels.
export type LesionClass = string;

export interface QualityWarning {
  code: string;
  message: string;
}

export interface QualityCheck {
  code: "face" | "resolution" | "sharpness" | "lighting";
  label: string;
  passed: boolean;
}

export interface ImageQuality {
  usable: boolean;
  face_count: number;
  quality_score: number;
  warnings: QualityWarning[];
  checks: QualityCheck[];
}

export interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Concern {
  label: ConcernLabel;
  display_name: string;
  probability: number;
  confidence_level: ConfidenceLevel;
  status: ConcernStatus;
  explanation: string;
  /** Whether the score held when the photo was mirrored and cropped. Null if untested. */
  steady: boolean | null;
  /** Rows of 0-1 values covering `analyzed_region`: where the evidence was. */
  attention: number[][] | null;
}

export interface Detection {
  id: string;
  class: LesionClass;
  confidence: number;
  bbox: BoundingBox;
}

export interface Recommendation {
  id: string;
  concern: ConcernLabel;
  title: string;
  text: string;
  priority: "general" | "professional_evaluation";
  source_type: "educational";
}

export interface ModelStatus {
  classifier: "trained" | "heuristic_placeholder";
  detector: "trained" | "heuristic_placeholder";
  registry_version: string;
  note: string;
}

export interface AnalyzeResponse {
  request_id: string;
  quality: ImageQuality;
  analyzed_region: BoundingBox | null;
  concerns: Concern[];
  detections: Detection[];
  recommendations: Recommendation[];
  professional_evaluation_suggested: boolean;
  model_status: ModelStatus;
}
