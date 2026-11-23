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
  source: 'soil' | 'diagnosis' | 'crop' | 'stage';
  title: string;
  detail: string;
}

export type ChemicalUnavailableReason =
  | 'healthy'
  | 'no_diagnosis'
  | 'no_protocol'
  | 'low_confidence'
  | 'no_cure'
  | 'symptom_only';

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
}

export interface AdvisoryParams {
  analysisId: string;
  area: number;
  areaUnit: AreaUnit;
  lang: Lang;
  /** How much of the field is affected. Changes the recommendation. */
  spread?: Spread | null;
}

export type AdvisoryReport =
  | { kind: 'url'; url: string; fileName: string }
  | { kind: 'unavailable' };

export interface ShareMessage {
  text: string;
}
