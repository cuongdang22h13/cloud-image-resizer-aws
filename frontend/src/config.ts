export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export const CONFIG = {
  API_URL: `${API_BASE_URL}/api/signed-url`,
  MAX_FILE_SIZE: 10 * 1024 * 1024, // 10 MiB, labelled MB in the interface
  ALLOWED_TYPES: ["image/jpeg", "image/png", "image/webp", "image/gif"] as const,
  POLLING_INTERVAL: 2000,
  MAX_POLLING_ATTEMPTS: 90,
  API_TIMEOUT_MS: 15000,
  UPLOAD_TIMEOUT_MS: 120000,
  PROCESSING_TIMEOUT_MS: 180000,
} as const;

export const SIZE_LABELS: Record<number, string> = {
  320: "XS",
  640: "MD",
  1024: "LG",
};
