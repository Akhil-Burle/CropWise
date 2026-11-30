import { z } from 'zod';
import { AreaUnitSchema, DoseSchema, LangSchema, QuantitySchema } from './common';
import { NutrientKeySchema, NutrientStatusSchema } from './soil';

export const ToxicityClassSchema = z.enum(['red', 'yellow', 'blue', 'green']);

export const OwnProductStatusSchema = z.enum([
  'use_it',
  'repeat_group',
  'not_for_problem',
  'not_for_crop',
  'season_limit',
  'not_working',
  'harvest_soon',
  'not_needed',
  'not_sure',
  'unknown',
  'organic_only',
]);

/** GET /products: the chemical products the advice knows. */
export const ProductSchema = z.object({
  id: z.string(),
  name: z.string(),
  active: z.string(),
  family: z.string(),
  resistanceCode: z.string(),
  phiDays: z.number().int(),
  toxicity: ToxicityClassSchema,
});

/** POST /products/identify: which product is on this pack. */
export const ProductIdentifySchema = z.object({
  status: z.enum(['matched', 'strength_differs', 'banned', 'restricted', 'not_listed', 'unreadable']),
  chemicalId: z.string().nullish(),
  name: z.string().nullish(),
  actives: z.array(z.string()),
  strengths: z.array(z.number().nullable()),
  message: z.string(),
  text: z.string(),
});

export const ChemicalAdvisorySchema = z.object({
  productName: z.string().nullish(),
  activeIngredient: z.string(),
  formulation: z.string(),
  dose: DoseSchema,
  water: DoseSchema,
  tank: z
    .object({ tankSizeL: z.number().positive(), tankCount: z.number().int().positive(), dosePerTank: QuantitySchema })
    .nullish(),
  toxicity: z.object({ class: ToxicityClassSchema, label: z.string(), description: z.string().nullish() }),
  phiDays: z.number().int().nonnegative(),
  reentryHours: z.number().nullish(),
  sprayTiming: z.string().nullish(),
  maxApplications: z.number().int().nullish(),
  intervalDays: z.number().int().nullish(),
  ppe: z.array(
    z.object({
      id: z.string(),
      label: z.string(),
      icon: z.enum(['gloves', 'mask', 'goggles', 'coverall', 'boots', 'cap']),
      required: z.boolean().nullish(),
    }),
  ),
  storage: z.array(z.string()).nullish(),
  disposal: z.array(z.string()).nullish(),
  firstAid: z.array(z.string()).nullish(),
  warnings: z.array(z.string()).nullish(),
  complianceNote: z.string(),
  rotationNote: z.string().nullish(),
  requiresAcknowledgement: z.boolean().nullish(),
  safeHarvestDate: z.string().nullish(),
  why: z.string().nullish(),
  resistanceCode: z.string().nullish(),
  waitUntil: z.string().nullish(),
  nearbyWarnings: z.array(z.string()).nullish(),
});

export const AdviceInputSchema = z.object({
  id: z.enum(['crop', 'stage', 'area', 'leaf_photo', 'spread', 'soil', 'sprays', 'harvest', 'own_product', 'tank', 'organic_only', 'nearby']),
  used: z.boolean(),
  value: z.string().nullish(),
});

export const OrganicAdvisorySchema = z.object({
  agents: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      type: z.enum(['fungal', 'bacterial', 'botanical', 'other']),
      dose: DoseSchema,
      method: z.string(),
      timing: z.string(),
      frequency: z.string(),
    }),
  ),
  effectiveness: z.object({
    relativePct: z.number().min(0).max(100),
    onsetDays: z.number().nonnegative(),
    note: z.string(),
  }),
  recipes: z
    .array(
      z.object({
        id: z.string(),
        title: z.string(),
        yields: z.string(),
        prepTime: z.string(),
        ingredients: z.array(z.object({ name: z.string(), quantity: z.string() })),
        steps: z.array(z.string()),
        shelfLife: z.string(),
        caution: z.string().nullish(),
      }),
    )
    .nullish(),
  traps: z
    .array(z.object({ name: z.string(), detail: z.string(), perArea: QuantitySchema.nullish() }))
    .nullish(),
  companionCrops: z.array(z.object({ name: z.string(), benefit: z.string() })).nullish(),
  amendments: z
    .array(
      z.object({
        id: z.string(),
        nutrient: NutrientKeySchema,
        nutrientStatus: NutrientStatusSchema,
        product: z.string(),
        dose: DoseSchema,
        timing: z.string(),
        note: z.string(),
      }),
    )
    .nullish(),
  culturalPractices: z.array(z.string()).nullish(),
  usage: z.string().nullish(),
});

const StepSchema = z.object({
  when: z.enum(['today', 'day3', 'day7', 'day14', 'ongoing']),
  dayOffset: z.number().int(),
  title: z.string(),
  detail: z.string(),
});

const KnowledgeSchema = z.object({
  status: z.enum(['draft', 'reviewed']),
  reviewedBy: z.string().nullish(),
  reviewedOn: z.string().nullish(),
  sources: z.array(z.object({ title: z.string(), org: z.string() })),
});

const CostBreakdownSchema = z.object({
  total: z.number(),
  perArea: z.number(),
  lines: z.array(z.object({ label: z.string(), amount: z.number() })),
});

export const DualAdvisorySchema = z.object({
  id: z.string(),
  analysisId: z.string(),
  cropName: z.string(),
  diseaseName: z.string().nullish(),
  isHealthy: z.boolean(),
  lowConfidence: z.boolean().nullish(),
  area: z.number().positive(),
  areaUnit: AreaUnitSchema,
  chemical: ChemicalAdvisorySchema.nullish(),
  chemicalUnavailableReason: z
    .enum(['healthy', 'no_diagnosis', 'no_protocol', 'low_confidence', 'no_cure', 'symptom_only', 'harvest_soon', 'season_limit', 'not_working', 'organic_only'])
    .nullish(),
  organic: OrganicAdvisorySchema,
  cost: z.object({
    currency: z.string(),
    chemical: CostBreakdownSchema.nullish(),
    organic: CostBreakdownSchema,
    note: z.string().nullish(),
  }),
  rationale: z
    .array(z.object({ source: z.enum(['soil', 'diagnosis', 'crop', 'stage', 'history']), title: z.string(), detail: z.string() }))
    .nullish(),
  disclaimer: z.string(),
  saved: z.boolean().nullish(),
  generatedAt: z.string(),
  contentLang: LangSchema.nullish(),
  // Added by the decision engine (backend/cropwise_api/advisory). The mock engine leaves them out.
  headline: z.string().nullish(),
  summary: z.string().nullish(),
  howItSpreads: z.string().nullish(),
  recommendation: z
    .enum(['monitor', 'organic_first', 'combined', 'chemical_advised', 'remove_and_protect', 'investigate', 'see_expert', 'soil_only'])
    .nullish(),
  recommendationText: z.string().nullish(),
  urgency: z.enum(['none', 'low', 'medium', 'high']).nullish(),
  confidenceTier: z.enum(['sure', 'likely', 'unsure']).nullish(),
  spread: z.enum(['few', 'some', 'most']).nullish(),
  steps: z.array(StepSchema).nullish(),
  watchFor: z.array(z.string()).nullish(),
  callExpertIf: z.array(z.string()).nullish(),
  knowledge: KnowledgeSchema.nullish(),
  chemicalNote: z.string().nullish(),
  machineTranslated: z.boolean().nullish(),
  // What the farmer added on the phone (earlier sprays, next picking, a product at home)
  planNotes: z.array(z.string()).nullish(),
  harvestInDays: z.number().int().nullish(),
  ownProduct: z
    .object({
      chemicalId: z.string().nullish(),
      name: z.string().nullish(),
      status: OwnProductStatusSchema,
      message: z.string(),
    })
    .nullish(),
  spraysUsed: z.number().int().nullish(),
  inputs: z.array(AdviceInputSchema).nullish(),
});

export const AdvisoryReportSchema = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('url'), url: z.string(), fileName: z.string() }),
  z.object({ kind: z.literal('unavailable') }),
]);

export const ShareMessageSchema = z.object({ text: z.string().min(1) });
export const SavedSchema = z.object({ saved: z.boolean() });

export type ChemicalAdvisoryDto = z.infer<typeof ChemicalAdvisorySchema>;
export type OrganicAdvisoryDto = z.infer<typeof OrganicAdvisorySchema>;
export type DualAdvisoryDto = z.infer<typeof DualAdvisorySchema>;
export const RiskSchema = z.object({
  cropId: z.string(),
  ruleId: z.enum(['late_blight', 'apple_scab', 'grape_downy_mildew', 'wet_weather']),
  basis: z.enum(['published', 'rule_of_thumb']),
  canDiagnose: z.boolean(),
  level: z.enum(['none', 'moderate', 'high']),
  phase: z.enum(['recent', 'now', 'coming']).nullish(),
  fromDate: z.string().nullish(),
  toDate: z.string().nullish(),
  facts: z.record(z.union([z.number(), z.array(z.number())])).nullish(),
  daysChecked: z.number().int(),
  citation: z.string(),
});

export const PassportSchema = z.object({
  issuedOn: z.string(),
  cropName: z.string(),
  status: z.enum(['safe', 'wait', 'no_chemical', 'unknown']),
  safeFrom: z.string().nullish(),
  daysToSafe: z.number().int(),
  lastChemicalDaysAgo: z.number().int().nullish(),
  chemicalCount: z.number().int(),
  organicCount: z.number().int(),
  sprays: z.array(z.object({ date: z.string(), product: z.string(), type: z.enum(['chemical', 'organic']), phiDays: z.number().int().nullish(), safeFrom: z.string().nullish() })),
  text: z.string(),
  code: z.string(),
  qr: z.string(),
});

export const PassportVerifySchema = z.object({
  valid: z.boolean(),
  reason: z.enum(['not_a_record', 'changed']).nullish(),
  lines: z.array(z.string()).nullish(),
});

export type RiskDto = z.infer<typeof RiskSchema>;
export type PassportDto = z.infer<typeof PassportSchema>;
export type PassportVerifyDto = z.infer<typeof PassportVerifySchema>;
export type ProductDto = z.infer<typeof ProductSchema>;
export type ProductIdentifyDto = z.infer<typeof ProductIdentifySchema>;
export type AdvisoryReportDto = z.infer<typeof AdvisoryReportSchema>;
