import type { AreaUnit, ISODate, Lang, Localized, Quantity } from './common';
import type { NutrientKey, NutrientStatus } from './soil';

/** CIB&RC-style label colour classes. */
export type ToxicityClass = 'red' | 'yellow' | 'blue' | 'green';

/** A dose expressed per unit area and as a total for the entered area. */
export interface Dose {
  perArea: Quantity;
  total: Quantity;
}

export type PpeIcon = 'gloves' | 'mask' | 'goggles' | 'coverall' | 'boots' | 'cap';

export interface PpeItem {
  id: string;
  label: string;
  icon: PpeIcon;
  required: boolean;
}

export interface TankMix {
  tankSizeL: number;
  tankCount: number;
  dosePerTank: Quantity;
}

export interface ChemicalAdvisory {
  productName: string | null;
  activeIngredient: string;
  formulation: string;
  dose: Dose;
  water: Dose;
  tank: TankMix | null;
  toxicity: { class: ToxicityClass; label: string; description: string };
  phiDays: number;
  reentryHours: number | null;
  sprayTiming: string;
  maxApplications: number | null;
  intervalDays: number | null;
  ppe: PpeItem[];
  storage: string[];
  disposal: string[];
  firstAid: string[];
  warnings: string[];
  complianceNote: string;
  rotationNote: string | null;
  requiresAcknowledgement: boolean;
  /** First day it is safe to harvest if sprayed today (ISO date). Only from the decision engine. */
  safeHarvestDate: string | null;
  /** One plain sentence on why this product. */
  why: string | null;
  /** FRAC or IRAC mode-of-action group, e.g. "FRAC M03". */
  resistanceCode: string | null;
  /** Earliest day for this spray, when an earlier chemical spray was recent (ISO date). */
  waitUntil: string | null;
  /** Safety sentences for what the farmer said is near the field (bees, water, animals). */
  nearbyWarnings: string[];
}

export interface BioAgent {
  id: string;
  name: string;
  type: 'fungal' | 'bacterial' | 'botanical' | 'other';
  dose: Dose;
  method: string;
  timing: string;
  frequency: string;
}

export interface Recipe {
  id: string;
  title: string;
  yields: string;
  prepTime: string;
  ingredients: { name: string; quantity: string }[];
  steps: string[];
  shelfLife: string;
  caution: string | null;
}

export interface SoilAmendment {
  id: string;
  nutrient: NutrientKey;
  nutrientStatus: NutrientStatus;
  product: string;
  dose: Dose;
  timing: string;
  note: string;
}

export interface OrganicAdvisory {
  agents: BioAgent[];
  effectiveness: { relativePct: number; onsetDays: number; note: string };
  recipes: Recipe[];
  traps: { name: string; detail: string; perArea: Quantity | null }[];
  companionCrops: { name: string; benefit: string }[];
  amendments: SoilAmendment[];
  culturalPractices: string[];
  /** How to use the listed options together (one at a time, switch each spray). */
  usage: string | null;
}

export interface CostBreakdown {
  total: number;
  perArea: number;
  lines: { label: string; amount: number }[];
}

export interface CostComparison {
  currency: string;
  chemical: CostBreakdown | null;
  organic: CostBreakdown;
  note: string;
}

export interface RationaleItem {
  source: 'soil' | 'diagnosis' | 'crop' | 'stage' | 'history';
  title: string;
  detail: string;
}

export type ChemicalUnavailableReason =
  | 'healthy'
  | 'no_diagnosis'
  | 'no_protocol'
  | 'low_confidence'
  | 'no_cure'
  | 'symptom_only'
  | 'harvest_soon'
  | 'season_limit'
  | 'not_working'
  | 'organic_only';

export type Recommendation =
  | 'monitor'
  | 'organic_first'
  | 'combined'
  | 'chemical_advised'
  | 'remove_and_protect'
  | 'investigate'
  | 'see_expert'
  | 'soil_only';
export type Urgency = 'none' | 'low' | 'medium' | 'high';
export type ConfidenceTier = 'sure' | 'likely' | 'unsure';
/** How much of the field shows the problem, as told by the farmer. */
export type Spread = 'few' | 'some' | 'most';

export interface AdviceStep {
  when: 'today' | 'day3' | 'day7' | 'day14' | 'ongoing';
  dayOffset: number;
  title: string;
  detail: string;
}

export interface KnowledgeInfo {
  status: 'draft' | 'reviewed';
  reviewedBy: string | null;
  reviewedOn: string | null;
  sources: { title: string; org: string }[];
}

export interface DualAdvisory extends Localized {
  id: string;
  analysisId: string;
  cropName: string;
  diseaseName: string | null;
  isHealthy: boolean;
  lowConfidence: boolean;
  area: number;
  areaUnit: AreaUnit;
  chemical: ChemicalAdvisory | null;
  chemicalUnavailableReason: ChemicalUnavailableReason | null;
  organic: OrganicAdvisory;
  cost: CostComparison;
  rationale: RationaleItem[];
  disclaimer: string;
  saved: boolean;
  generatedAt: ISODate;
  /** Decision-engine fields. Null when the demo (mock) engine produced the advisory. */
  headline: string | null;
  summary: string | null;
  howItSpreads: string | null;
  recommendation: Recommendation | null;
  recommendationText: string | null;
  urgency: Urgency | null;
  confidenceTier: ConfidenceTier | null;
  spread: Spread | null;
  steps: AdviceStep[];
  watchFor: string[];
  callExpertIf: string[];
  knowledge: KnowledgeInfo | null;
  chemicalNote: string | null;
  machineTranslated: boolean;
  /** How the farmer's own information (earlier sprays, next picking, product at home) changed the advice. */
  planNotes: string[];
  harvestInDays: number | null;
  ownProduct: OwnProductCheck | null;
  /** How many earlier sprays from this season the engine took into account. */
  spraysUsed: number;
  /** Every input the advice can use, and whether this advice used it ("What this advice is based on"). */
  inputs: AdviceInput[];
}

export type AdviceInputId =
  | 'crop'
  | 'stage'
  | 'area'
  | 'leaf_photo'
  | 'spread'
  | 'soil'
  | 'sprays'
  | 'harvest'
  | 'own_product'
  | 'tank'
  | 'organic_only'
  | 'nearby';

export interface AdviceInput {
  id: AdviceInputId;
  used: boolean;
  /** A short token (a count, a number of days, a choice) that the app writes out in the farmer's language. */
  value: string | null;
}

/** What can be near a field. */
export type NearbyThing = 'bees' | 'water' | 'livestock';

/* ---------- Disease risk from the weather ---------- */

/** The farm's hourly weather, local clock: the last two days and the next few. */
export interface HourlyWeather {
  farmId: string;
  /** Local time now, same clock as the hours ("2026-12-01T09:00"). */
  now: string;
  hours: { time: string; tempC: number | null; rhPct: number | null; rainMm: number | null }[];
}

export type RiskLevel = 'none' | 'moderate' | 'high';

/** Is the weather right for a disease on this crop? Rules in backend/cropwise_api/advisory/data/disease_risk.json. */
export interface DiseaseRisk {
  cropId: string;
  ruleId: 'late_blight' | 'apple_scab' | 'grape_downy_mildew' | 'wet_weather';
  /** published = a published forecasting rule; rule_of_thumb = a general rule that can only say "moderate". */
  basis: 'published' | 'rule_of_thumb';
  /** True when "Check my crop" can look for it from a leaf photo. */
  canDiagnose: boolean;
  level: RiskLevel;
  phase: 'recent' | 'now' | 'coming' | null;
  fromDate: ISODate | null;
  toDate: ISODate | null;
  /** The numbers behind the answer (humid hours, lowest temperature, rain), written out by the app. */
  facts: Record<string, number | number[]>;
  daysChecked: number;
  citation: string;
}

/* ---------- Spray passport ---------- */

export interface PassportInput {
  farmerName: string;
  /** Village, district, state as the farmer wrote them. */
  place: string;
  cropId: string;
  area: number;
  areaUnit: AreaUnit;
  sprays: { product: string; chemicalId?: string | null; type: 'chemical' | 'organic'; doneOn: ISODate; phiDays?: number | null }[];
}

export type PassportStatus = 'safe' | 'wait' | 'no_chemical' | 'unknown';

/** A farmer's spray record with the safe-to-harvest day, as text with a check code and a QR code. Self-reported. */
export interface Passport {
  issuedOn: ISODate;
  cropName: string;
  status: PassportStatus;
  safeFrom: ISODate | null;
  daysToSafe: number;
  lastChemicalDaysAgo: number | null;
  chemicalCount: number;
  organicCount: number;
  sprays: { date: ISODate; product: string; type: 'chemical' | 'organic'; phiDays: number | null; safeFrom: ISODate | null }[];
  text: string;
  code: string;
  /** The QR code as an SVG data URI. */
  qr: string;
}

export interface PassportVerification {
  valid: boolean;
  reason: 'not_a_record' | 'changed' | null;
  lines: string[];
}

export type OwnProductStatus =
  | 'use_it'
  | 'repeat_group'
  | 'not_for_problem'
  | 'not_for_crop'
  | 'season_limit'
  | 'not_working'
  | 'harvest_soon'
  | 'not_needed'
  | 'not_sure'
  | 'unknown'
  | 'organic_only';

/** The answer to "can I use the product I already have?". */
export interface OwnProductCheck {
  chemicalId: string | null;
  name: string | null;
  status: OwnProductStatus;
  message: string;
}

/** A chemical product the advice knows (GET /products). */
export interface Product {
  id: string;
  name: string;
  active: string;
  family: string;
  resistanceCode: string;
  phiDays: number;
  toxicity: ToxicityClass;
}

/** What is on a pesticide pack (POST /products/identify). */
export interface ProductIdentity {
  status: 'matched' | 'strength_differs' | 'banned' | 'restricted' | 'not_listed' | 'unreadable';
  chemicalId: string | null;
  name: string | null;
  actives: string[];
  strengths: (number | null)[];
  message: string;
  text: string;
}

/** An earlier spray on the field, sent with the advice request. */
export interface SprayRecord {
  product: string;
  chemicalId?: string | null;
  type: 'chemical' | 'organic';
  daysAgo: number;
  outcome?: SprayOutcome | null;
}

export type SprayOutcome = 'better' | 'same' | 'worse';

export interface AdvisoryParams {
  analysisId: string;
  area: number;
  areaUnit: AreaUnit;
  lang: Lang;
  /** How much of the field is affected. Changes the recommendation. */
  spread?: Spread | null;
  /** Days to the next picking: products with a longer waiting period are not offered. */
  harvestInDays?: number | null;
  /** Earlier sprays on this field (rotation, season limits, whether they worked). */
  sprays?: SprayRecord[];
  /** Sprayer tank size in litres. */
  tankL?: number | null;
  /** Chemical id of a product the farmer already has. */
  ownProduct?: string | null;
  /** The farmer farms organically: no chemical product is shown. */
  organicOnly?: boolean;
  /** What is near the field: safety warnings, and a safer product when there is a choice. */
  nearby?: NearbyThing[];
}

export type AdvisoryReport =
  | { kind: 'url'; url: string; fileName: string }
  | { kind: 'unavailable' };

export interface ShareMessage {
  text: string;
}
