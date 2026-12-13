import type { StemInfoResponse, StemName } from "../api/client";
import type { MixerStateMap } from "../hooks/useMixerState";
import { StemTrack } from "./StemTrack";

interface StemGridProps {
  jobId: string;
  stems: StemInfoResponse[];
  tracks: MixerStateMap;
  effectiveGains: Record<StemName, number>;
  currentTime: number;
  duration: number;
  onToggleMute: (stem: StemName) => void;
  onToggleSolo: (stem: StemName) => void;
  onVolumeChange: (stem: StemName, volume: number) => void;
  onSeek: (seconds: number) => void;
}

export function StemGrid({
  jobId,
  stems,
  tracks,
  effectiveGains,
  currentTime,
  duration,
  onToggleMute,
  onToggleSolo,
  onVolumeChange,
  onSeek,
}: StemGridProps) {
  return (
    <div className="flex flex-col gap-3">
      {stems.map((stem) => (
        <StemTrack
          key={stem.stem_name}
          jobId={jobId}
          stem={stem}
          mixer={tracks[stem.stem_name]}
          effectiveGain={effectiveGains[stem.stem_name]}
          currentTime={currentTime}
          duration={duration}
          onToggleMute={() => onToggleMute(stem.stem_name)}
          onToggleSolo={() => onToggleSolo(stem.stem_name)}
          onVolumeChange={(v) => onVolumeChange(stem.stem_name, v)}
          onSeek={onSeek}
        />
      ))}
    </div>
  );
}
