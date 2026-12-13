import type { components } from "../types/openapi";

export type JobCreatedResponse = components["schemas"]["JobCreatedResponse"];
export type JobStatusResponse = components["schemas"]["JobStatusResponse"];
export type StemInfoResponse = components["schemas"]["StemInfoResponse"];
export type WaveformPeaksResponse = components["schemas"]["WaveformPeaksResponse"];
export type StemName = components["schemas"]["StemName"];
export type JobStatus = components["schemas"]["JobStatus"];

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function handleJsonResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let payload: ApiErrorPayload = {};
    try {
      payload = (await res.json()) as ApiErrorPayload;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(
      res.status,
      payload.error?.code ?? "http_error",
      payload.error?.message ?? `Request failed with status ${res.status}`,
      payload.error?.details
    );
  }
  return (await res.json()) as T;
}

export interface UploadProgress {
  loaded: number;
  total: number;
  percent: number;
}

export function uploadAudioFile(
  file: File,
  onProgress?: (progress: UploadProgress) => void
): Promise<JobCreatedResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", apiUrl("/api/v1/jobs"), true);

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && onProgress) {
        onProgress({
          loaded: evt.loaded,
          total: evt.total,
          percent: Math.round((evt.loaded / evt.total) * 100),
        });
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as JobCreatedResponse);
        } catch {
          reject(new ApiError(xhr.status, "parse_error", "Invalid server response."));
        }
      } else {
        let payload: ApiErrorPayload = {};
        try {
          payload = JSON.parse(xhr.responseText) as ApiErrorPayload;
        } catch {
          // ignore
        }
        reject(
          new ApiError(
            xhr.status,
            payload.error?.code ?? "upload_failed",
            payload.error?.message ?? `Upload failed (${xhr.status})`,
            payload.error?.details
          )
        );
      }
    };

    xhr.onerror = () => {
      reject(new ApiError(0, "network_error", "Network error during upload."));
    };

    const formData = new FormData();
    formData.append("file", file);
    formData.append("profile", "FULL");
    xhr.send(formData);
  });
}

export async function fetchJobStatus(jobId: string): Promise<JobStatusResponse> {
  const res = await fetch(apiUrl(`/api/v1/jobs/${jobId}`));
  return handleJsonResponse<JobStatusResponse>(res);
}

export async function fetchJobStems(jobId: string): Promise<StemInfoResponse[]> {
  const res = await fetch(apiUrl(`/api/v1/jobs/${jobId}/stems`));
  return handleJsonResponse<StemInfoResponse[]>(res);
}

export async function fetchStemWaveform(
  jobId: string,
  stemName: StemName
): Promise<WaveformPeaksResponse> {
  const res = await fetch(apiUrl(`/api/v1/jobs/${jobId}/stems/${stemName}/waveform`));
  return handleJsonResponse<WaveformPeaksResponse>(res);
}

export async function deleteJob(jobId: string): Promise<void> {
  const res = await fetch(apiUrl(`/api/v1/jobs/${jobId}`), { method: "DELETE" });
  if (!res.ok && res.status !== 204) {
    await handleJsonResponse(res);
  }
}
