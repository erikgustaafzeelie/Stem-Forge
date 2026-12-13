import { useRef, useState } from "react";
import { AlertCircle, AudioLines, Upload } from "lucide-react";
import type { UploadProgress } from "../api/client";

const ACCEPTED_EXTENSIONS = [".mp3", ".wav", ".flac", ".m4a"];
const MAX_BYTES = 200 * 1024 * 1024;

interface UploadZoneProps {
  onFileSelected: (file: File) => void;
  isUploading: boolean;
  uploadProgress: UploadProgress | null;
  error: string | null;
}

export function UploadZone({
  onFileSelected,
  isUploading,
  uploadProgress,
  error,
}: UploadZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const validateAndSubmit = (file: File | undefined) => {
    if (!file) return;
    setLocalError(null);
    const lower = file.name.toLowerCase();
    if (!ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setLocalError("Unsupported format. Please upload MP3, WAV, FLAC, or M4A.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setLocalError("File exceeds the 200 MB limit.");
      return;
    }
    onFileSelected(file);
  };

  const displayError = localError || error;

  return (
    <section className="mx-auto max-w-3xl">
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload audio file"
        onClick={() => !isUploading && inputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !isUploading) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!isUploading) {
            validateAndSubmit(e.dataTransfer.files[0]);
          }
        }}
        className={`group relative flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-12 text-center transition-colors ${
          dragging
            ? "border-[#00e5ff] bg-[#00e5ff]/5"
            : "border-[#2a2a2a] bg-[#141414] hover:border-[#00e5ff]/60 hover:bg-[#1c1c1c]"
        } ${isUploading ? "pointer-events-none opacity-80" : ""}`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".mp3,.wav,.flac,.m4a,audio/*"
          className="hidden"
          onChange={(e) => validateAndSubmit(e.target.files?.[0])}
          data-testid="file-upload-input"
        />

        <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-2xl bg-[#1c1c1c] ring-1 ring-[#2a2a2a] group-hover:ring-[#00e5ff]/50">
          {isUploading ? (
            <AudioLines className="h-8 w-8 animate-pulse text-[#00e5ff]" />
          ) : (
            <Upload className="h-8 w-8 text-[#00e5ff]" />
          )}
        </div>

        <h2 className="font-[family-name:var(--font-display)] text-2xl font-bold tracking-tight text-white">
          {isUploading ? "Uploading Track..." : "Drop your track to forge 6 stems + MIDI"}
        </h2>
        <p className="mt-2 max-w-md text-sm text-zinc-400">
          Separates Lead Vocals, Backing Vocals, Bass Guitar, Drums, Guitar, and Synth (Piano +
          Other) with synchronized waveforms and Standard MIDI transcription.
        </p>

        <div className="mt-6 flex flex-wrap items-center justify-center gap-2 font-mono text-xs text-zinc-500">
          <span className="rounded bg-[#1c1c1c] px-2.5 py-1 ring-1 ring-[#2a2a2a]">MP3</span>
          <span className="rounded bg-[#1c1c1c] px-2.5 py-1 ring-1 ring-[#2a2a2a]">WAV</span>
          <span className="rounded bg-[#1c1c1c] px-2.5 py-1 ring-1 ring-[#2a2a2a]">FLAC</span>
          <span className="rounded bg-[#1c1c1c] px-2.5 py-1 ring-1 ring-[#2a2a2a]">M4A</span>
          <span className="px-2">•</span>
          <span>Up to 200 MB / 15 min</span>
          <span className="px-2">•</span>
          <span>24h retention</span>
        </div>

        {isUploading && uploadProgress && (
          <div className="mt-8 w-full max-w-md">
            <div className="mb-1.5 flex justify-between font-mono text-xs text-zinc-300">
              <span>Uploading audio</span>
              <span>{uploadProgress.percent}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-[#2a2a2a]">
              <div
                className="h-full bg-[#00e5ff] transition-all"
                style={{ width: `${uploadProgress.percent}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {displayError && (
        <div
          role="alert"
          className="mt-4 flex items-center gap-3 rounded-xl border border-[#ff6b35]/40 bg-[#ff6b35]/10 px-4 py-3 text-sm text-[#ff6b35]"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{displayError}</span>
        </div>
      )}

      <p className="mt-4 text-center text-xs text-zinc-500">
        AI stem separation and audio-to-MIDI transcription are best-effort and may contain audio
        artifacts or approximate notes.
      </p>
    </section>
  );
}
