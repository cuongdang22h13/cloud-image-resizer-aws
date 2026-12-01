import { useState, useCallback } from "react";
import { API_BASE_URL, CONFIG } from "../config";
import { fetchWithTimeout } from "../lib/http";

export type UploadPhase =
    | "idle"
    | "requesting-url"
    | "uploading"
    | "processing"
    | "done"
    | "error";

export interface UploadState {
    phase: UploadPhase;
    progress: number;
    statusText: string;
    error: string | null;
}

export interface ResizedResult {
    sizes: Record<string, string>;
    processedAt: string;
}

function sanitize(filename: string): string {
    const ext = filename.split(".").pop() ?? "jpg";
    const name = filename
        .replace(/\.[^/.]+$/, "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/[^a-zA-Z0-9]/g, "-")
        .replace(/-+/g, "-")
        .toLowerCase();
    return `${name}.${ext}`;
}

function validate(file: File): void {
    if (file.size === 0) {
        throw new Error("Tệp ảnh rỗng. Vui lòng chọn ảnh khác.");
    }
    if (file.size > CONFIG.MAX_FILE_SIZE) {
        throw new Error(
            `File quá lớn — tối đa ${CONFIG.MAX_FILE_SIZE / 1024 / 1024}MB`
        );
    }
    if (
        file.type &&
        !(CONFIG.ALLOWED_TYPES as readonly string[]).includes(file.type)
    ) {
        throw new Error(`Định dạng không hỗ trợ. Chấp nhận: JPEG, PNG, WebP, GIF`);
    }
}

async function uploadXHR(
    url: string,
    file: File,
    contentType: string,
    uploadHeaders: Record<string, string>,
    onProgress: (pct: number, loaded: string, total: string) => void
): Promise<void> {
    return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();

        xhr.upload.addEventListener("progress", (e) => {
            if (!e.lengthComputable) return;
            const pct = Math.round((e.loaded / e.total) * 100);
            const fmt = (b: number) =>
                b < 1024 * 1024
                    ? `${(b / 1024).toFixed(1)} KB`
                    : `${(b / 1024 / 1024).toFixed(1)} MB`;
            onProgress(pct, fmt(e.loaded), fmt(e.total));
        });

        xhr.addEventListener("load", () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                resolve();
            } else {
                reject(new Error(`Upload thất bại (${xhr.status})`));
            }
        });

        xhr.addEventListener("error", () => reject(new Error("Lỗi kết nối mạng")));
        xhr.addEventListener("timeout", () => reject(new Error("Upload quá thời gian chờ 120 giây. Vui lòng thử lại.")));
        xhr.addEventListener("abort", () => reject(new Error("Upload đã bị hủy.")));

        xhr.open("PUT", url);
        xhr.timeout = CONFIG.UPLOAD_TIMEOUT_MS;
        xhr.setRequestHeader("Content-Type", contentType);
        for (const [header, value] of Object.entries(uploadHeaders)) {
            xhr.setRequestHeader(header, value);
        }
        xhr.send(file);
    });
}

async function pollMetadata(
    url: string,
    maxAttempts: number,
    onAttempt: (i: number) => void
): Promise<{ sizes: Record<string, string>; processedAt?: string }> {
    const deadline = Date.now() + CONFIG.PROCESSING_TIMEOUT_MS;
    for (let i = 0; i < maxAttempts; i++) {
        const remainingMs = deadline - Date.now();
        if (remainingMs <= 0) break;
        onAttempt(i);

        const res = await fetchWithTimeout(url, { cache: "no-store" }, Math.min(CONFIG.API_TIMEOUT_MS, remainingMs));

        if (res.status === 404) {
            await new Promise((r) => setTimeout(r, Math.min(CONFIG.POLLING_INTERVAL, Math.max(0, deadline - Date.now()))));
            continue;
        }

        if (!res.ok) {
            throw new Error(`Không đọc được metadata (${res.status})`);
        }

        const data = (await res.json()) as {
            status?: string;
            error?: string;
            sizes?: Record<string, string>;
            processed_at?: string;
            processedAt?: string;
        };

        if (data.status === "failed") {
            throw new Error(data.error || "Không thể xử lý ảnh");
        }

        if (data.status === "completed" && data.sizes && Object.keys(data.sizes).length === 3) {
            return {
                sizes: data.sizes,
                processedAt: data.processed_at || data.processedAt,
            };
        }

        await new Promise((r) => setTimeout(r, Math.min(CONFIG.POLLING_INTERVAL, Math.max(0, deadline - Date.now()))));
    }

    const totalSeconds = CONFIG.PROCESSING_TIMEOUT_MS / 1000;
    throw new Error(`Timeout — ảnh chưa được xử lý sau ${totalSeconds} giây`);
}

export function useFileUpload() {
    const [file, setFile] = useState<File | null>(null);
    const [preview, setPreview] = useState<string>("");
    const [state, setState] = useState<UploadState>({
        phase: "idle",
        progress: 0,
        statusText: "",
        error: null,
    });
    const [result, setResult] = useState<ResizedResult | null>(null);

    const set = useCallback((patch: Partial<UploadState>) => {
        setState((s) => ({ ...s, ...patch }));
    }, []);

    const selectFile = useCallback(
        (f: File) => {
            try {
                validate(f);
            } catch (err) {
                setFile(null);
                setPreview("");
                setResult(null);
                set({ phase: "error", error: (err as Error).message });
                return;
            }

            setFile(f);
            setResult(null);
            set({ phase: "idle", error: null, progress: 0, statusText: "" });

            const reader = new FileReader();
            reader.onload = (e) => setPreview(e.target?.result as string);
            reader.readAsDataURL(f);
        },
        [set]
    );

    const clearFile = useCallback(() => {
        setFile(null);
        setPreview("");
        setResult(null);
        setState({ phase: "idle", progress: 0, statusText: "", error: null });
    }, []);

    const upload = useCallback(async () => {
        if (!file) return;
        setResult(null);

        try {
            set({
                phase: "requesting-url",
                progress: 5,
                statusText: "Đang tạo upload URL...",
                error: null,
            });

            const sanitizedName = sanitize(file.name);
            const res = await fetchWithTimeout(CONFIG.API_URL, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    filename: sanitizedName,
                    contentType: file.type || "image/jpeg",
                    fileSize: file.size,
                }),
            }, CONFIG.API_TIMEOUT_MS);

            if (!res.ok) {
                throw new Error((await res.text()) || "Không lấy được signed URL");
            }

            const data = (await res.json()) as {
                uploadUrl: string;
                uploadHeaders?: Record<string, string>;
                objectName: string;
                metadataPath: string;
            };

            set({ phase: "uploading", progress: 10, statusText: "Đang upload ảnh..." });

            await uploadXHR(data.uploadUrl, file, file.type || "image/jpeg", data.uploadHeaders || {}, (pct, loaded, total) => {
                set({
                    progress: 10 + Math.round(pct * 0.7),
                    statusText: `Upload: ${loaded} / ${total}`,
                });
            });

            set({
                phase: "processing",
                progress: 82,
                statusText: "Đang resize ảnh trên AWS...",
            });

            const metadataUrl = new URL(data.metadataPath, API_BASE_URL || window.location.origin).toString();

            const meta = await pollMetadata(metadataUrl, CONFIG.MAX_POLLING_ATTEMPTS, (i) => {
                const pct = 82 + Math.round(((i + 1) / CONFIG.MAX_POLLING_ATTEMPTS) * 17);
                set({
                    progress: Math.min(99, pct),
                    statusText: `Đang xử lý... (${i + 1}/${CONFIG.MAX_POLLING_ATTEMPTS})`,
                });
            });

            setResult({
                sizes: meta.sizes,
                processedAt: meta.processedAt || new Date().toISOString(),
            });
            set({ phase: "done", progress: 100, statusText: "Hoàn thành!" });
        } catch (err) {
            set({
                phase: "error",
                error: (err as Error).message || "Có lỗi xảy ra",
                progress: 0,
                statusText: "",
            });
        }
    }, [file, set]);

    return { file, preview, state, result, selectFile, clearFile, upload };
}
