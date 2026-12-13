import { Loader2, Pause, Play, RotateCcw, Volume2 } from "lucide-react";

interface MixerTransportProps {
  isPlaying: boolean;
  isBuffering: boolean;
  currentTime: number;
  duration: number;
  masterVolume: number;
  onTogglePlay: () => void;
  onSeek: (seconds: number) => void;
  onMasterVolumeChange: (vol: number) => void;
  onResetMixer: () => void;
}

function formatTimecode(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "00:00.0";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  const tenths = Math.floor((sec % 1) * 10);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${tenths}`;
}

export function MixerTransport({
  isPlaying,
  isBuffering,
  currentTime,
  duration,
  masterVolume,
  onTogglePlay,
  onSeek,
  onMasterVolumeChange,
  onResetMixer,
}: MixerTransportProps) {
  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-[#2a2a2a] bg-[#141414] px-5 py-4">
      <button
        type="button"
        onClick={onTogglePlay}
        aria-label={isPlaying ? "Pause playback" : "Play all stems"}
        className="flex h-11 w-11 items-center justify-center rounded-full bg-[#00e5ff] text-black transition-transform hover:scale-105 active:scale-95"
      >
        {isBuffering ? (
          <Loader2 className="h-5 w-5 animate-spin" />
        ) : isPlaying ? (
          <Pause className="h-5 w-5 fill-current" />
        ) : (
          <Play className="ml-0.5 h-5 w-5 fill-current" />
        )}
      </button>

      <div className="font-mono text-sm tabular-nums text-zinc-200">
        <span>{formatTimecode(currentTime)}</span>
        <span className="mx-1.5 text-zinc-600">/</span>
        <span className="text-zinc-400">{formatTimecode(duration)}</span>
      </div>

      <div className="flex min-w-[180px] flex-1 items-center">
        <input
          type="range"
          min={0}
          max={duration || 1}
          step={0.05}
          value={Math.min(currentTime, duration || 1)}
          onChange={(e) => onSeek(Number(e.target.value))}
          aria-label="Master timeline seek"
          className="h-1.5 w-full cursor-pointer accent-[#00e5ff]"
        />
      </div>

      <div className="flex items-center gap-2">
        <Volume2 className="h-4 w-4 text-zinc-400" />
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={masterVolume}
          onChange={(e) => onMasterVolumeChange(Number(e.target.value))}
          aria-label="Master volume"
          className="h-1.5 w-24 cursor-pointer accent-[#00e5ff]"
        />
        <span className="w-10 text-right font-mono text-xs text-zinc-400">
          {Math.round(masterVolume * 100)}%
        </span>
      </div>

      <button
        type="button"
        onClick={onResetMixer}
        title="Reset solo/mute/volume"
        className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#1c1c1c] px-3 py-1.5 text-xs text-zinc-300 hover:border-zinc-500 hover:text-white"
      >
        <RotateCcw className="h-3.5 w-3.5" />
        Reset
      </button>
    </div>
  );
}
