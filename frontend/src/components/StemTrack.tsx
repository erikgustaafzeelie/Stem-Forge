import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import WaveSurfer from "wavesurfer.js";
import { Download, Info, Music, Piano } from "lucide-react";
import { apiUrl, fetchStemWaveform, type StemInfoResponse } from "../api/client";
import type { TrackMixerState } from "../hooks/useMixerState";
import { MidiPreview } from "./MidiPreview";

interface StemTrackProps {
  jobId: string;
  stem: StemInfoResponse;
  mixer: TrackMixerState;
  effectiveGain: number;
  currentTime: number;
  duration: number;
  onToggleMute: () => void;
  onToggleSolo: () => void;
  onVolumeChange: (volume: number) => void;
  onSeek: (seconds: number) => void;
}

export function StemTrack({
  jobId,
  stem,
  mixer,
  effectiveGain,
  currentTime,
  duration,
  onToggleMute,
  onToggleSolo,
  onVolumeChange,
  onSeek,
}: StemTrackProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const [showMidi, setShowMidi] = useState(false);

  const { data: waveform } = useQuery({
    queryKey: ["waveform", jobId, stem.stem_name],
    queryFn: () => fetchStemWaveform(jobId, stem.stem_name),
    staleTime: Infinity,
  });

  // Initialize WaveSurfer v7 with pre-computed server peaks (no full WAV decode in browser!)
  useEffect(() => {
    if (!containerRef.current || !waveform) return;

    const ws = WaveSurfer.create({
      container: containerRef.current,
      height: 56,
      waveColor: `${stem.color}55`,
      progressColor: stem.color,
      cursorColor: "#ffffff",
      cursorWidth: 1,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      normalize: true,
      interact: true,
      peaks: [waveform.peaks],
      duration: waveform.duration,
    });

    ws.on("interaction", (newTime: number) => {
      onSeek(newTime);
    });

    wsRef.current = ws;
    return () => {
      ws.destroy();
      wsRef.current = null;
    };
  }, [waveform, stem.color, onSeek]);

  // Sync playhead cursor with master transport clock
  useEffect(() => {
    const ws = wsRef.current;
    const total = waveform?.duration || duration;
    if (!ws || !total || total <= 0) return;
    const progress = Math.max(0, Math.min(1, currentTime / total));
    ws.seekTo(progress);
  }, [currentTime, duration, waveform?.duration]);

  const isAudible = effectiveGain > 0;

  return (
    <div
      className={`rounded-2xl border bg-[#141414] p-4 transition-colors ${
        isAudible ? "border-[#2a2a2a]" : "border-[#1f1f1f] opacity-65"
      }`}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center">
        {/* Track Controls */}
        <div className="flex w-full shrink-0 flex-col gap-2 lg:w-64">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className="h-3 w-3 rounded-full"
                style={{ backgroundColor: stem.color }}
              />
              <h3 className="font-semibold text-white">{stem.label}</h3>
              {stem.stem_name === "synth" && (
                <span
                  title="Composite of Demucs piano + other stems; may contain non-synth instruments."
                  className="text-zinc-400 hover:text-zinc-200"
                >
                  <Info className="h-3.5 w-3.5" />
                </span>
              )}
              {stem.is_experimental && (
                <span className="rounded bg-[#ff6b35]/15 px-1.5 py-0.5 font-mono text-[10px] text-[#ff6b35]">
                  EXP MIDI
                </span>
              )}
            </div>

            <span className="font-mono text-[11px] text-zinc-500">
              {stem.midi_note_count} notes
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onToggleMute}
              aria-pressed={mixer.muted}
              aria-label={`Mute ${stem.label}`}
              className={`h-7 w-8 rounded font-mono text-xs font-bold transition-colors ${
                mixer.muted
                  ? "bg-[#ff6b35] text-black"
                  : "bg-[#1c1c1c] text-zinc-300 ring-1 ring-[#2a2a2a] hover:text-white"
              }`}
            >
              M
            </button>
            <button
              type="button"
              onClick={onToggleSolo}
              aria-pressed={mixer.soloed}
              aria-label={`Solo ${stem.label}`}
              className={`h-7 w-8 rounded font-mono text-xs font-bold transition-colors ${
                mixer.soloed
                  ? "bg-[#00e5ff] text-black"
                  : "bg-[#1c1c1c] text-zinc-300 ring-1 ring-[#2a2a2a] hover:text-white"
              }`}
            >
              S
            </button>

            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={mixer.volume}
              onChange={(e) => onVolumeChange(Number(e.target.value))}
              aria-label={`${stem.label} volume`}
              className="h-1.5 flex-1 cursor-pointer"
              style={{ accentColor: stem.color }}
            />
          </div>
        </div>

        {/* Waveform */}
        <div className="min-w-0 flex-1 rounded-xl bg-[#0d0d0d] px-3 py-2 ring-1 ring-[#1f1f1f]">
          <div ref={containerRef} className="w-full cursor-pointer" />
        </div>

        {/* Stem Actions */}
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={() => setShowMidi((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
              showMidi
                ? "border-[#00e5ff] bg-[#00e5ff]/10 text-[#00e5ff]"
                : "border-[#2a2a2a] bg-[#1c1c1c] text-zinc-300 hover:border-zinc-500 hover:text-white"
            }`}
          >
            <Piano className="h-3.5 w-3.5" />
            MIDI
          </button>

          <a
            href={apiUrl(stem.wav_url)}
            download={`${stem.stem_name}.wav`}
            className="inline-flex items-center gap-1 rounded-lg border border-[#2a2a2a] bg-[#1c1c1c] px-2.5 py-1.5 text-xs text-zinc-300 hover:border-zinc-500 hover:text-white"
            title={`Download ${stem.label} WAV`}
          >
            <Download className="h-3.5 w-3.5" />
            WAV
          </a>

          <a
            href={apiUrl(stem.midi_url)}
            download={`${stem.stem_name}.mid`}
            className="inline-flex items-center gap-1 rounded-lg border border-[#2a2a2a] bg-[#1c1c1c] px-2.5 py-1.5 text-xs text-zinc-300 hover:border-zinc-500 hover:text-white"
            title={`Download ${stem.label} MIDI`}
          >
            <Music className="h-3.5 w-3.5" />
            MID
          </a>
        </div>
      </div>

      {showMidi && <MidiPreview stem={stem} onClose={() => setShowMidi(false)} />}
    </div>
  );
}
