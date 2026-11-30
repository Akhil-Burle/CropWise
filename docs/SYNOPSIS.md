# CropWise — Project Synopsis
**Title:** CropWise: Pesticide Usage Advisory and Organic Farming Awareness System with CNN-Based Crop Disease Classification
**Context:** VTU community/societal project, RV Institute of Technology and Management.
## Abstract
CropWise is a multilingual web and Android application that helps farmers understand possible crop diseases, interpret Soil Health Cards, compare chemical and organic management options, and track treatments and harvest waiting periods. The machine learning component fine-tunes **convolutional neural networks (CNNs)** for leaf image classification and compares two CNN backbones on the same held-out images. Their classification quality, computational requirements and failure cases are documented for college project review, including a test on field photos from outside the training data. Soil-card OCR and the advisory rules engine are separate components.
## Problem statement
Farmers may struggle to distinguish visually similar crop symptoms, interpret soil reports, calculate field-specific treatment quantities and maintain treatment records. Language and connectivity constraints can also limit access to information. CropWise brings these workflows together and measures how well a CNN trained on public datasets carries over to real field photos.
## Objectives
1. Develop and fine-tune a CNN with a common healthy/disease label set.
2. Compare CNN backbones using identical dataset splits and reproducible evaluation procedures.
3. Present aggregate and per-class results, confusion matrices, latency and model size for college review, and test the served model on independent field photos.
4. Integrate a validated inference path with the backend, recording model provenance.
5. Extract Soil Health Card readings through separate OCR and user confirmation.
6. Provide reviewed chemical and organic options, field-area calculations and treatment tracking.
7. Support farmer and agronomist roles, local languages, cached reads and offline submission.
## Methodology
Collect and verify labeled leaf images, document sources and permissions, and define supported crops/classes. Remove duplicates and keep related images from the same plant or capture session together before producing shared train/validation/test manifests. Fine-tune pretrained CNNs: EfficientNet-B0 first, then ConvNeXt-Tiny on the same manifests. Final variants depend on available hardware and dataset suitability.
Use validation data for tuning and checkpoint selection. Keep test data untouched until final evaluation. Compare accuracy, macro precision/recall/F1, per-class scores, confusion matrices, inference latency, checkpoint size and training time, with paired statistical tests on the same test images. Reserve separate field-photo test sets and report them separately. Record preprocessing, random seeds, pretrained weights, split versions, tuning budgets and hardware.
Evaluate confidence calibration separately and choose the app's confidence threshold on validation data. Disease classification alone does not measure severity, affected leaf area or treatment dosage; these require separately validated methods or reviewed rules.
## Architecture
```mermaid
flowchart TD
    U[Farmer or agronomist] --> UI[React web / Capacitor Android]
    UI --> S[Hooks and service interfaces]
    S --> P[Records kept on the phone]
    S --> API[FastAPI on the local machine]
    API --> W[Analysis worker]
    W --> CNN[CNN inference]
    W --> OCR[Separate soil-card OCR]
    CNN --> R[Confidence and class-reliability checks]
    OCR --> C[Farmer confirms extracted values]
    R --> A[Reviewed advisory rules]
    C --> A
    A --> API
    CNN --> E[Evaluation on held-out and field test images]
    E --> F[Comparison tables, figures and reports]
```
## Modules and technology
| Module | Technology / responsibility |
| --- | --- |
| Web | React, Vite, Tailwind and React Router |
| Android | Shared frontend packaged with Capacitor |
| State and data boundary | Zustand, TypeScript, Zod and service adapters |
| Disease classification | Python/PyTorch fine-tuning of pretrained CNNs (EfficientNet-B0, ConvNeXt-Tiny) |
| Evaluation | Shared metrics, CSV exports, paired tests, field tests and figures |
| Soil interpretation | Separate OCR (RapidOCR), extracted-value confirmation and history |
| Backend | FastAPI with background analysis workers |
| Storage | Farmer records on the phone; uploads and analyses on the local server |
| Advisory and tracking | Reviewed protocols, field quantities, treatment records and reminders; the spray history (resistance groups, season limits, waiting periods, whether a spray helped), the next picking date, organic-only farming, what is near the field (bees, water, animals) and a pesticide the farmer already has (pack label read by OCR, banned and restricted ingredients flagged) change the advice, and every advice lists the inputs it was based on and those it did not use; a weather-based disease-risk warning (published rules) comes before the disease shows up, and a spray passport gives a buyer-readable, tamper-evident spray record |
| Accessibility | English, Hindi and Kannada, read-aloud, large controls, offline cache and outbox |
## Expected outcomes and college review evidence
Deliver a trained CNN and a reproducible comparison of two CNN backbones: dataset/class counts, split documentation, training curves, per-class metrics, confusion matrices, paired statistics and timing measurements, plus a field evaluation on photos from outside the training sources. Discuss quality versus computational cost and make an evidence-based deployment recommendation.
All scores must come from actual experiments. No accuracy target is represented as an achieved result, and generalization claims must be limited to tested data.
## Current status and limitations
The repository contains the website and Android app (demo data, or the real backend), the backend API, soil-card OCR and a rule-based advice engine. The ML folder includes an executable source-download and data-preparation pipeline, explicit label mappings and shared versioned split manifests. Three CNN runs were trained: EfficientNet-B0 (internal test accuracy 0.970), ConvNeXt-Tiny (0.976; better than EfficientNet-B0 on the same test images, paired test p = 4e-5), and ConvNeXt-Tiny retrained with real-world photos, which the app serves for 23 crops (lemon and malabar spinach are excluded after a data audit and weak results). The website and Android app have a demo build and a production build that keeps each farmer's records on the phone. Without retraining, the advice also uses the farmer's spray history, next picking date, sprayer size and a pesticide already at home, and a check can use up to three leaf photos, whose answers are averaged (simulated gain on independent field photos: 43% to 58% with three photos).
Leaf classification covers only the selected classes and cannot diagnose every disease or nutrient issue. A field evaluation on public datasets ([FIELD_EVALUATION.md](FIELD_EVALUATION.md)) found 99.5% accuracy on held-out photos from the training sources but 43% on an independent field dataset, so the classifier is not ready for farmers' photos; field training data and expert-reviewed protocols are required before practical use. Demo results are not validated agricultural advice.
