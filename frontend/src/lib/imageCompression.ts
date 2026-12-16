const COMPRESS_THRESHOLD_BYTES = 1 * 1024 * 1024;
const MAX_DIMENSION_PX = 1600;
const JPEG_QUALITY = 0.84;
const COMPRESSION_TIMEOUT_MS = 5000;

const COMPRESSIBLE_IMAGE_TYPES = new Set(['image/jpeg', 'image/jpg', 'image/png', 'image/webp']);

function jpegFilename(originalName: string): string {
  const trimmed = (originalName || 'photo').trim();
  const stem = trimmed.replace(/\.[^.]+$/, '') || 'photo';
  return `${stem}.jpg`;
}

/**
 * Downscales large candidate photos client-side before upload so mobile 5G
 * uploads complete quickly and stay under Vercel's ~4.5 MB proxy fallback cap.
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

    img.onload = () => {
      try {
        const width = img.naturalWidth || img.width;
        const height = img.naturalHeight || img.height;
        if (!width || !height) {
          finish(file);
          return;
        }
        const scale = Math.min(1, MAX_DIMENSION_PX / Math.max(width, height));
        const targetWidth = Math.max(1, Math.round(width * scale));
        const targetHeight = Math.max(1, Math.round(height * scale));

        const canvas = document.createElement('canvas');
        canvas.width = targetWidth;
        canvas.height = targetHeight;
        const ctx = canvas.getContext('2d');
        if (!ctx) {
          finish(file);
          return;
        }

        // Fill white background so transparent PNGs compress cleanly as JPEG.
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, targetWidth, targetHeight);
        ctx.drawImage(img, 0, 0, targetWidth, targetHeight);

        canvas.toBlob(
          (blob) => {
            if (!blob || blob.size === 0 || blob.size >= file.size) {
              finish(file);
              return;
            }
            const compressed = new File([blob], jpegFilename(file.name), {
              type: 'image/jpeg',
              lastModified: file.lastModified || Date.now(),
            });
            finish(compressed);
          },
          'image/jpeg',
          JPEG_QUALITY,
        );
      } catch {
        finish(file);
      }
    };

    img.onerror = () => finish(file);
    img.src = objectUrl;
  });
}
