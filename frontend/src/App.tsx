import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioWaveform, Trash2 } from "lucide-react";
import {
  deleteJob,
  fetchJobStatus,
  fetchJobStems,
  uploadAudioFile,
  type UploadProgress,
} from "./api/client";
import { DownloadBundle } from "./components/DownloadBundle";
import { JobProgress } from "./components/JobProgress";
import { MixerTransport } from "./components/MixerTransport";
import { SongMetaBadge } from "./components/SongMetaBadge";
import { StemGrid } from "./components/StemGrid";
import { UploadZone } from "./components/UploadZone";
import { useJobSSE } from "./hooks/useJobSSE";
import { useMixerState } from "./hooks/useMixerState";
import { useMultiTrackPlayer } from "./hooks/useMultiTrackPlayer";

const STORAGE_KEY = "stemforge_active_job_id";

function getInitialJobId(): string | null {
  const match = window.location.pathname.match(/^\/jobs\/([0-9a-f-]{36})$/i);
  if (match) return match[1];
  return window.localStorage.getItem(STORAGE_KEY);
}

export function App() {
  const queryClient = useQueryClient();
  const [jobId, setJobId] = useState<string | null>(getInitialJobId);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<UploadProgress | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const persistJobId = useCallback((id: string | null) => {
    setJobId(id);
    if (id) {
      window.localStorage.setItem(STORAGE_KEY, id);
      window.history.replaceState(null, "", `/jobs/${id}`);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
      window.history.replaceState(null, "", "/");
    }
  }, []);

  const {
    data: job,
    error: jobError,
    refetch: refetchJob,
  } = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => fetchJobStatus(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });

  // Clear stale job ID if backend returns 404 (e.g., expired)
  useEffect(() => {
    if (jobError) {
      persistJobId(null);
    }
  }, [jobError, persistJobId]);

  const isInProgress = Boolean(
    jobId && (!job || job.status === "queued" || job.status === "processing")
  );

  const { snapshot, connected } = useJobSSE(jobId, isInProgress, () => {
    void refetchJob();
    void queryClient.invalidateQueries({ queryKey: ["stems", jobId] });
  });

  const effectiveStatus = snapshot?.status ?? job?.status ?? "queued";
  const effectiveProgress = snapshot?.progress ?? job?.progress ?? 0;
  const effectiveStage = snapshot?.stage ?? job?.stage ?? "Queued";
  const effectiveQueuePos = snapshot?.queue_position ?? job?.queue_position ?? null;
  const effectiveError = snapshot?.error_message ?? job?.error_message ?? null;

  const isComplete = effectiveStatus === "complete";

  const { data: stems = [] } = useQuery({
    queryKey: ["stems", jobId],
    queryFn: () => fetchJobStems(jobId!),
    enabled: Boolean(jobId) && isComplete,
  });

  const mixer = useMixerState();
  const player = useMultiTrackPlayer(stems, mixer.effectiveGains);

  // Keyboard shortcut: Space to play/pause when studio view is active
  useEffect(() => {
    if (!isComplete || stems.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Space" && e.target === document.body) {
        e.preventDefault();
        player.togglePlay();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isComplete, stems.length, player]);

  const handleFileSelected = async (file: File) => {
    setUploadError(null);
    setIsUploading(true);
    setUploadProgress({ loaded: 0, total: file.size, percent: 0 });
    try {
      const created = await uploadAudioFile(file, setUploadProgress);
      persistJobId(created.job_id);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setIsUploading(false);
      setUploadProgress(null);
    }
  };

  const handleCancelOrReset = async () => {
    player.pause();
    const idToDelete = jobId;
    persistJobId(null);
    mixer.resetMixer();
    if (idToDelete) {
      try {
        await deleteJob(idToDelete);
      } catch {
        // ignore network errors on cancel
      }
      queryClient.removeQueries({ queryKey: ["job", idToDelete] });
      queryClient.removeQueries({ queryKey: ["stems", idToDelete] });
    }
  };

  return (
    <div className="min-h-screen bg-[#090909] text-zinc-100">
      <header className="border-b border-[#2a2a2a] bg-[#0e0e0e]/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#00e5ff]/10 ring-1 ring-[#00e5ff]/40">
              <AudioWaveform className="h-5 w-5 text-[#00e5ff]" />
            </div>
            <div>
              <h1 className="font-[family-name:var(--font-display)] text-lg font-bold tracking-tight text-white">
                StemForge
              </h1>
              <p className="font-mono text-[11px] text-zinc-500">
                6-STEM AI SEPARATION &amp; MIDI STUDIO
              </p>
            </div>
          </div>

          {jobId && (
            <button
              type="button"
              onClick={handleCancelOrReset}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#141414] px-3 py-1.5 text-xs font-medium text-zinc-300 hover:border-[#ff6b35]/60 hover:text-[#ff6b35]"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Cancel / Start Over
            </button>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-10">
        {!jobId ? (
          <UploadZone
            onFileSelected={handleFileSelected}
            isUploading={isUploading}
            uploadProgress={uploadProgress}
            error={uploadError}
          />
        ) : !isComplete ? (
          <JobProgress
            filename={job?.filename ?? "Uploaded Track"}
            status={effectiveStatus}
            progress={effectiveProgress}
            stage={effectiveStage}
            queuePosition={effectiveQueuePos}
            connected={connected}
            errorMessage={effectiveError}
            onCancel={handleCancelOrReset}
          />
        ) : (
          <div className="flex flex-col gap-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="font-[family-name:var(--font-display)] text-2xl font-bold text-white">
                  {job?.filename}
                </h2>
                <div className="mt-2">
                  <SongMetaBadge
                    bpm={job?.bpm}
                    bpmConfidence={job?.bpm_confidence}
                    musicalKey={job?.musical_key}
                    keyConfidence={job?.key_confidence}
                    durationSeconds={job?.duration_seconds}
                  />
                </div>
              </div>

              <DownloadBundle jobId={jobId} />
            </div>

            <MixerTransport
              isPlaying={player.isPlaying}
              isBuffering={player.isBuffering}
              currentTime={player.currentTime}
              duration={player.duration || job?.duration_seconds || 0}
              masterVolume={mixer.masterVolume}
              onTogglePlay={player.togglePlay}
              onSeek={player.seek}
              onMasterVolumeChange={mixer.setMasterVolume}
              onResetMixer={mixer.resetMixer}
            />

            <StemGrid
              jobId={jobId}
              stems={stems}
              tracks={mixer.tracks}
              effectiveGains={mixer.effectiveGains}
              currentTime={player.currentTime}
              duration={player.duration || job?.duration_seconds || 0}
              onToggleMute={mixer.toggleMute}
              onToggleSolo={mixer.toggleSolo}
              onVolumeChange={mixer.setVolume}
              onSeek={player.seek}
            />

            <p className="text-center text-xs text-zinc-500">
              AI stem separation and audio-to-MIDI transcription are best-effort and may contain
              audio artifacts or approximate notes. Files are automatically purged after 24 hours.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
