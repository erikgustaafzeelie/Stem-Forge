import { AlertTriangle, Loader2, Radio, X } from "lucide-react";
import type { JobStatus } from "../api/client";

interface JobProgressProps {
  filename: string;
  status: JobStatus;
  progress: number;
  stage: string;
  queuePosition: number | null;
  connected: boolean;
  errorMessage?: string | null;
  onCancel: () => void;
}

export function JobProgress({
  filename,
  status,
  progress,
  stage,
  queuePosition,
  connected,
  errorMessage,
  onCancel,
}: JobProgressProps) {
  const isError = status === "error";

  return (
    <section
      aria-live="polite"
      className="mx-auto max-w-2xl rounded-2xl border border-[#2a2a2a] bg-[#141414] p-8"
    >
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-xs font-mono uppercase tracking-wider text-zinc-400">
            <Radio
              className={`h-3.5 w-3.5 ${
                connected ? "text-[#00e5ff]" : "text-zinc-500"
              }`}
            />
            <span>{connected ? "Live SSE Stream" : "Syncing status"}</span>
            {queuePosition !== null && status === "queued" && (
              <span className="rounded bg-[#1c1c1c] px-2 py-0.5 text-[#00e5ff]">
                Queue #{queuePosition}
              </span>
            )}
          </div>
          <h2 className="mt-2 font-[family-name:var(--font-display)] text-xl font-bold text-white">
            {filename}
          </h2>
        </div>

        <button
          type="button"
          onClick={onCancel}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#1c1c1c] px-3 py-1.5 text-xs font-medium text-zinc-300 hover:border-zinc-500 hover:text-white"
        >
          <X className="h-3.5 w-3.5" />
          Cancel
        </button>
      </div>

      {isError ? (
        <div
          role="alert"
          className="mt-6 flex items-start gap-3 rounded-xl border border-[#ff6b35]/40 bg-[#ff6b35]/10 p-4 text-sm text-[#ff6b35]"
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-semibold">Separation failed</p>
            <p className="mt-1 text-zinc-300">{errorMessage || "An unexpected error occurred."}</p>
          </div>
        </div>
      ) : (
        <div className="mt-8">
          <div className="mb-2 flex items-center justify-between">
            <span className="flex items-center gap-2 text-sm text-zinc-200">
              <Loader2 className="h-4 w-4 animate-spin text-[#00e5ff]" />
              {stage}
            </span>
            <span className="font-mono text-sm font-semibold text-[#00e5ff]">{progress}%</span>
          </div>
          <div className="h-2.5 overflow-hidden rounded-full bg-[#1c1c1c] ring-1 ring-[#2a2a2a]">
            <div
              className="h-full bg-[#00e5ff] transition-all duration-300"
              style={{ width: `${Math.max(2, progress)}%` }}
            />
          </div>
          <p className="mt-4 text-xs text-zinc-500">
            You can safely refresh this page — your session will reconnect automatically.
          </p>
        </div>
      )}
    </section>
  );
}
