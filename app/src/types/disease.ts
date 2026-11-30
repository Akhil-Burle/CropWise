import type { Localized } from './common';

export type Severity = 'none' | 'low' | 'moderate' | 'high';

export interface DiseaseAlternative {
  diseaseId: string | null;
  name: string;
  probability: number;
}

export interface DiseasePrediction extends Localized {
  id: string;
  cropId: string;
  /** Null when the leaf is healthy. */
  diseaseId: string | null;
  name: string;
  scientificName: string | null;
  isHealthy: boolean;
  /** 0–1. */
  confidence: number;
  /** Threshold the service used to flag low confidence (0–1). */
  confidenceThreshold: number;
  lowConfidence: boolean;
  alternatives: DiseaseAlternative[];
  description: string;
  symptoms: string[];
  /** Null when the model only classifies and does not estimate severity. */
  severity: Severity | null;
  affectedAreaPct: number | null;
  leafImageUrl: string | null;
  /** How many leaf photos were averaged (1 unless the farmer added more). */
  photoCount: number;
  /** With several photos: whether each one alone gave the same answer. */
  photosAgree: boolean | null;
  /** The photo with the model's evidence painted on it, made on request. Null when there was no leaf photo. */
  attentionUrl: string | null;
}
