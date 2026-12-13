import { useEffect, useRef, useState } from "react";
import { Midi } from "@tonejs/midi";
import { Play, Square, X } from "lucide-react";
import { apiUrl, type StemInfoResponse } from "../api/client";

interface MidiNote {
  midi: number;
  name: string;
  time: number;
  duration: number;
  velocity: number;
}

interface MidiPreviewProps {
  stem: StemInfoResponse;
  onClose: () => void;
}

function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

export function MidiPreview({ stem, onClose }: MidiPreviewProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [notes, setNotes] = useState<MidiNote[]>([]);
  const [duration, setDuration] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [auditioning, setAuditioning] = useState(false);
  const synthCtxRef = useRef<AudioContext | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    fetch(apiUrl(stem.midi_url))
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to fetch MIDI (${res.status})`);
        return res.arrayBuffer();
      })
      .then((buf) => {
        if (cancelled) return;
        const parsed = new Midi(buf);
        const allNotes: MidiNote[] = [];
        for (const track of parsed.tracks) {
          for (const n of track.notes) {
            allNotes.push({
              midi: n.midi,
              name: n.name,
              time: n.time,
              duration: n.duration,
              velocity: n.velocity,
            });
          }
        }
        setNotes(allNotes);
        setDuration(Math.max(parsed.duration, stem.duration_seconds ?? 1));
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to parse MIDI file");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
      synthCtxRef.current?.close().catch(() => undefined);
    };
  }, [stem.midi_url, stem.duration_seconds]);

  // Draw Piano Roll on canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || loading) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.fillStyle = "#0d0d0d";
    ctx.fillRect(0, 0, w, h);

    if (notes.length === 0) {
      ctx.fillStyle = "#71717a";
      ctx.font = "13px JetBrains Mono, monospace";
      ctx.fillText("No MIDI notes detected in this stem.", 16, h / 2);
      return;
    }

    const pitches = notes.map((n) => n.midi);
    const minPitch = Math.max(0, Math.min(...pitches) - 3);
    const maxPitch = Math.min(127, Math.max(...pitches) + 3);
    const pitchSpan = Math.max(12, maxPitch - minPitch + 1);
    const totalDur = Math.max(0.5, duration);

    // Subtle horizontal grid lines
    ctx.strokeStyle = "#1f1f1f";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 6; i++) {
      const y = (h / 6) * i;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }

    // Draw note rectangles
    const noteHeight = Math.max(4, h / pitchSpan);
    for (const n of notes) {
      const x = (n.time / totalDur) * w;
      const nw = Math.max(3, (n.duration / totalDur) * w);
      const y = h - ((n.midi - minPitch + 1) / pitchSpan) * h;
      ctx.fillStyle = stem.color;
      ctx.globalAlpha = 0.4 + 0.6 * Math.min(1, n.velocity);
      ctx.fillRect(x, y, nw, noteHeight - 1);
    }
    ctx.globalAlpha = 1;
  }, [notes, duration, loading, stem.color]);

  const stopAudition = () => {
    synthCtxRef.current?.close().catch(() => undefined);
    synthCtxRef.current = null;
    setAuditioning(false);
  };

  const toggleAudition = () => {
    if (auditioning) {
      stopAudition();
      return;
    }
    if (notes.length === 0) return;

    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new AudioCtx();
    synthCtxRef.current = ctx;
    setAuditioning(true);

    const now = ctx.currentTime + 0.05;
    const previewNotes = notes.slice(0, 120);
    let maxEnd = 0;

    for (const n of previewNotes) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = stem.stem_name === "drums" ? "triangle" : "sine";
      osc.frequency.value = midiToFreq(n.midi);

      const start = now + n.time;
      const end = start + Math.max(0.06, Math.min(2.0, n.duration));
      maxEnd = Math.max(maxEnd, end);

      gain.gain.setValueAtTime(0.001, start);
      gain.gain.exponentialRampToValueAtTime(0.12 * Math.max(0.2, n.velocity), start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, end);

      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(end + 0.02);
    }

    window.setTimeout(() => {
      if (synthCtxRef.current === ctx) {
        stopAudition();
      }
    }, Math.max(500, (maxEnd - now) * 1000 + 100));
  };

  const pitchRange =
    notes.length > 0
      ? `${notes.reduce((a, b) => (a.midi < b.midi ? a : b)).name} – ${
          notes.reduce((a, b) => (a.midi > b.midi ? a : b)).name
        }`
      : "—";

  return (
    <div className="mt-3 rounded-xl border border-[#2a2a2a] bg-[#0d0d0d] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3 font-mono text-xs text-zinc-300">
          <span className="font-semibold text-white">MIDI Piano Roll</span>
          <span>Notes: {notes.length}</span>
          <span>Range: {pitchRange}</span>
          {stem.is_experimental && (
            <span className="rounded bg-[#ff6b35]/15 px-2 py-0.5 text-[#ff6b35]">
              Experimental
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleAudition}
            disabled={loading || notes.length === 0}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a2a2a] bg-[#1c1c1c] px-2.5 py-1 text-xs text-zinc-200 hover:border-[#00e5ff] disabled:opacity-40"
          >
            {auditioning ? <Square className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            {auditioning ? "Stop Synth" : "Audition MIDI"}
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close MIDI preview"
            className="rounded-lg p-1 text-zinc-400 hover:bg-[#1c1c1c] hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {error ? (
        <p className="text-xs text-[#ff6b35]">{error}</p>
      ) : (
        <canvas
          ref={canvasRef}
          width={900}
          height={140}
          className="h-[140px] w-full rounded-lg border border-[#1f1f1f]"
        />
      )}
    </div>
  );
}
