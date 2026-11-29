/**
 * Quick photo check before a leaf photo is sent: too dark, too bright, blurry or too small.
 * A bad photo is the most common reason for a wrong diagnosis, and retaking it costs one tap.
 * The check only warns; the farmer can always send the photo anyway.
 *
 * Measured on a copy shrunk to 256 px (longest side), in luma (Rec.601):
 *   brightness = mean, contrast = standard deviation, sharpness = variance of the 4-neighbour Laplacian.
 * Limits were set on 275 training photos from all 11 dataset sources, plus blurred/darkened copies
 * of them (ml/, Nov 2026):
 *   - sharpness: real photos p1 = 28, Gaussian blur of 2 px (at 256 px) p95 = 11  → blurry below 15
 *   - brightness: real photos p1 = 78, photos darkened to 25 % p99 = 53           → dark below 55
 *   - real photos p99 = 216 (leaves on white paper are the brightest)            → too bright above 235
 *   - the model reads 224 px; a shorter side than that is a screenshot or a forwarded thumbnail.
 * Effect on the served model (ml/results/CNN_TRAINING_LOG.md sections 17 and 18): photos this check warns about are
 * 7 points less accurate on real-world validation photos (0.76 against 0.83), but it warns on few photos.
 */
export interface PhotoStats {
  mean: number;
  std: number;
  sharpness: number;
  shortSide: number;
}

export type PhotoIssue = 'dark' | 'bright' | 'blurry' | 'small';

export const QUALITY_LIMITS = { darkMean: 55, brightMean: 235, washedOutMean: 200, washedOutStd: 12, blurry: 15, minShortSide: 224, analysisSide: 256 } as const;

/** Stats from RGBA pixels (as returned by canvas getImageData). `shortSide` is of the original photo. */
export function statsFromPixels(rgba: Uint8ClampedArray, width: number, height: number, shortSide: number): PhotoStats {
  const n = width * height;
  const luma = new Float32Array(n);
  let sum = 0;
  for (let i = 0, p = 0; i < n; i++, p += 4) {
    const y = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    luma[i] = y;
    sum += y;
  }
  const mean = sum / n;
  let sq = 0;
  for (let i = 0; i < n; i++) sq += (luma[i] - mean) ** 2;
  let lapSum = 0;
  let lapSq = 0;
  let count = 0;
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      const v = luma[i - 1] + luma[i + 1] + luma[i - width] + luma[i + width] - 4 * luma[i];
      lapSum += v;
      lapSq += v * v;
      count += 1;
    }
  }
  const lapMean = count ? lapSum / count : 0;
  return { mean, std: Math.sqrt(sq / n), sharpness: count ? lapSq / count - lapMean * lapMean : 0, shortSide };
}

/** At most the two problems that matter most, in the order the farmer should fix them. */
export function judgePhoto(s: PhotoStats): PhotoIssue[] {
  const L = QUALITY_LIMITS;
  const issues: PhotoIssue[] = [];
  if (s.shortSide < L.minShortSide) issues.push('small');
  if (s.mean < L.darkMean) issues.push('dark');
  else if (s.mean > L.brightMean || (s.mean > L.washedOutMean && s.std < L.washedOutStd)) issues.push('bright');
  // A dark photo always looks blurry to this measure; ask for light first.
  if (!issues.includes('dark') && s.sharpness < L.blurry) issues.push('blurry');
  return issues.slice(0, 2);
}

/** Null when the browser cannot decode the photo here; the upload then goes ahead unchecked. */
export async function checkPhoto(file: Blob): Promise<{ stats: PhotoStats; issues: PhotoIssue[] } | null> {
  if (typeof createImageBitmap !== 'function' || typeof document === 'undefined') return null;
  let bitmap: ImageBitmap | null = null;
  try {
    bitmap = await createImageBitmap(file);
    const { width, height } = bitmap;
    if (!width || !height) return null;
    const scale = Math.min(1, QUALITY_LIMITS.analysisSide / Math.max(width, height));
    const w = Math.max(3, Math.round(width * scale));
    const h = Math.max(3, Math.round(height * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.imageSmoothingQuality = 'medium';
    ctx.drawImage(bitmap, 0, 0, w, h);
    const stats = statsFromPixels(ctx.getImageData(0, 0, w, h).data, w, h, Math.min(width, height));
    return { stats, issues: judgePhoto(stats) };
  } catch {
    return null;
  } finally {
    bitmap?.close();
  }
}
