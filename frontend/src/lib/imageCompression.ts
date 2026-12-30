const COMPRESS_THRESHOLD_BYTES = 1 * 1024 * 1024;
const SECONDARY_TARGET_BYTES = 2 * 1024 * 1024;
const MAX_DIMENSION_PX = 1600;
const JPEG_QUALITY = 0.84;
const COMPRESSION_TIMEOUT_MS = 5000;

const COMPRESSIBLE_IMAGE_TYPES = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/webp']);

function jpegFilename(originalName: string): string {
  const trimmed = (originalName || 'photo').trim();
  const stem = trimmed.replace(/\.[^.]+$/, '') || 'photo';
  return `${stem}.jpg`;
}

function renderCompressedJpeg(
  img: HTMLImageElement,
  originalFile: File,
  maxDimension: number,
  quality: number,
): Promise<File | null> {
  const width = img.naturalWidth || img.width;
  const height = img.naturalHeight || img.height;
  if (!width || !height) return Promise.resolve(null);

  const scale = Math.min(1, maxDimension / Math.max(width, height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) return Promise.resolve(null);

  // Fill white background so transparent PNGs compress cleanly as JPEG.
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

  return new Promise<File | null>((resolve) => {
    canvas.toBlob(
      (blob) => {
        if (!blob || blob.size === 0 || blob.size >= originalFile.size) {
          resolve(null);
          return;
        }
        resolve(
          new File([blob], jpegFilename(originalFile.name), {
            type: 'image/jpeg',
            lastModified: originalFile.lastModified || Date.now(),
          }),
        );
      },
      'image/jpeg',
      quality,
    );
  });
}

/**
 * Downscales large candidate photos client-side before upload so mobile 5G
 * uploads complete quickly and stay safely under Vercel's proxy fallback cap.
 * Always falls back to the original File if the browser cannot process it.
 */
export async function preparePhotoForUpload(file: File): Promise<File> {
  if (typeof document === 'undefined' || typeof URL === 'undefined' || !URL.createObjectURL) {
    return file;
  }
  const type = (file.type || '').toLowerCase();
  if (!COMPRESSIBLE_IMAGE_TYPES.has(type) || file.size <= COMPRESS_THRESHOLD_BYTES) {
    return file;
  }

  return new Promise<File>((resolve) => {
    const objectUrl = URL.createObjectURL(file);
    const img = new Image();
    let settled = false;

    const finish = (result: File) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      URL.revokeObjectURL(objectUrl);
      resolve(result);
    };

    const timer = window.setTimeout(() => finish(file), COMPRESSION_TIMEOUT_MS);

    img.onload = async () => {
      try {
        const firstPass = await renderCompressedJpeg(img, file, MAX_DIMENSION_PX, JPEG_QUALITY);
        if (!firstPass) {
          finish(file);
          return;
        }
        if (firstPass.size > SECONDARY_TARGET_BYTES) {
          const secondPass = await renderCompressedJpeg(img, file, 1200, 0.72);
          if (secondPass && secondPass.size < firstPass.size) {
            finish(secondPass);
            return;
          }
        }
        finish(firstPass);
      } catch {
        finish(file);
      }
    };

    img.onerror = () => finish(file);
    img.src = objectUrl;
  });
}
