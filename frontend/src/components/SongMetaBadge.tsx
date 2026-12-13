import { Activity, Clock, Music2 } from "lucide-react";

interface SongMetaBadgeProps {
  bpm: number | null | undefined;
  bpmConfidence: number | null | undefined;
  musicalKey: string | null | undefined;
  keyConfidence: number | null | undefined;
  durationSeconds: number | null | undefined;
}

function formatDuration(seconds: number | null | undefined): string {
  if (!seconds || !Number.isFinite(seconds)) return "--:--";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function SongMetaBadge({
  bpm,
  bpmConfidence,
  musicalKey,
  keyConfidence,
  durationSeconds,
}: SongMetaBadgeProps) {
  return (
    <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
      <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#141414] px-3 py-1.5">
        <Activity className="h-3.5 w-3.5 text-[#00e5ff]" />
        <span className="text-zinc-400">BPM</span>
        <span className="font-semibold text-white">{bpm ? bpm.toFixed(1) : "—"}</span>
        {bpmConfidence != null && (
          <span className="text-[10px] text-zinc-500">({Math.round(bpmConfidence * 100)}%)</span>
        )}
      </div>

      <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#141414] px-3 py-1.5">
        <Music2 className="h-3.5 w-3.5 text-[#a855f7]" />
        <span className="text-zinc-400">KEY</span>
        <span className="font-semibold text-white">{musicalKey ?? "Unknown"}</span>
        {keyConfidence != null && (
          <span className="text-[10px] text-zinc-500">({Math.round(keyConfidence * 100)}%)</span>
        )}
      </div>

      <div className="flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#141414] px-3 py-1.5">
        <Clock className="h-3.5 w-3.5 text-zinc-400" />
        <span className="font-semibold text-white">{formatDuration(durationSeconds)}</span>
      </div>
    </div>
  );
}
