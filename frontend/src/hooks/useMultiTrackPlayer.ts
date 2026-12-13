import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl, type StemInfoResponse, type StemName } from "../api/client";

interface StemAudioNode {
  stemName: StemName;
  audio: HTMLAudioElement;
  gainNode: GainNode | null;
  sourceNode: MediaElementAudioSourceNode | null;
}

const DRIFT_THRESHOLD_SECONDS = 0.025;
const GAIN_TIME_CONSTANT = 0.015;

export function useMultiTrackPlayer(
  stems: StemInfoResponse[],
  effectiveGains: Record<StemName, number>
) {
  const [isPlaying, setIsPlaying] = useState(false);
  const [isBuffering, setIsBuffering] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const masterGainRef = useRef<GainNode | null>(null);
  const nodesRef = useRef<Map<StemName, StemAudioNode>>(new Map());
  const isPlayingRef = useRef(false);
  isPlayingRef.current = isPlaying;

  // Build <audio preload="metadata" crossorigin="anonymous"> elements for each stem
  useEffect(() => {
    const map = new Map<StemName, StemAudioNode>();
    let maxDur = 0;

    for (const stem of stems) {
      const audio = new Audio();
      audio.preload = "metadata";
      audio.crossOrigin = "anonymous";
      audio.src = apiUrl(stem.wav_url);
      if (stem.duration_seconds && stem.duration_seconds > maxDur) {
        maxDur = stem.duration_seconds;
      }
      audio.addEventListener("loadedmetadata", () => {
        if (Number.isFinite(audio.duration) && audio.duration > 0) {
          setDuration((prev) => Math.max(prev, audio.duration));
        }
      });
      map.set(stem.stem_name, {
        stemName: stem.stem_name,
        audio,
        gainNode: null,
        sourceNode: null,
      });
    }

    if (maxDur > 0) setDuration(maxDur);
    nodesRef.current = map;

    return () => {
      for (const node of map.values()) {
        node.audio.pause();
        node.audio.src = "";
        node.sourceNode?.disconnect();
        node.gainNode?.disconnect();
      }
      map.clear();
      setIsPlaying(false);
      setCurrentTime(0);
    };
  }, [stems]);

  // Lazily initialize AudioContext on first user interaction
  const ensureAudioGraph = useCallback(() => {
    if (!audioCtxRef.current) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      const master = ctx.createGain();
      master.gain.value = 1;
      master.connect(ctx.destination);
      audioCtxRef.current = ctx;
      masterGainRef.current = master;
    }

    const ctx = audioCtxRef.current;
    const master = masterGainRef.current!;

    for (const [stemName, node] of nodesRef.current.entries()) {
      if (!node.sourceNode) {
        const source = ctx.createMediaElementSource(node.audio);
        const gain = ctx.createGain();
        gain.gain.value = effectiveGains[stemName] ?? 1;
        source.connect(gain);
        gain.connect(master);
        node.sourceNode = source;
        node.gainNode = gain;
      }
    }

    if (ctx.state === "suspended") {
      void ctx.resume();
    }
  }, [effectiveGains]);

  // Smoothly update GainNode values when solo/mute/volume changes
  useEffect(() => {
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    const now = ctx.currentTime;
    for (const [stemName, node] of nodesRef.current.entries()) {
      if (node.gainNode) {
        const target = effectiveGains[stemName] ?? 0;
        node.gainNode.gain.setTargetAtTime(target, now, GAIN_TIME_CONSTANT);
      }
    }
  }, [effectiveGains]);

  const waitForBufferingGate = useCallback(async () => {
    const activeNodes = Array.from(nodesRef.current.values()).filter(
      (n) => (effectiveGains[n.stemName] ?? 0) > 0
    );
    const targets = activeNodes.length > 0 ? activeNodes : Array.from(nodesRef.current.values());

    const needsWait = targets.some((n) => n.audio.readyState < 3);
    if (!needsWait) return;

    setIsBuffering(true);
    await Promise.all(
      targets.map(
        (n) =>
          new Promise<void>((resolve) => {
            if (n.audio.readyState >= 3) {
              resolve();
              return;
            }
            const done = () => {
              n.audio.removeEventListener("canplay", done);
              n.audio.removeEventListener("error", done);
              resolve();
            };
            n.audio.addEventListener("canplay", done, { once: true });
            n.audio.addEventListener("error", done, { once: true });
            n.audio.load();
          })
      )
    );
    setIsBuffering(false);
  }, [effectiveGains]);

  const play = useCallback(async () => {
    if (nodesRef.current.size === 0) return;
    ensureAudioGraph();
    await waitForBufferingGate();

    const masterNode =
      nodesRef.current.get("vocals") ?? Array.from(nodesRef.current.values())[0];
    const startPos = masterNode ? masterNode.audio.currentTime : 0;

    for (const node of nodesRef.current.values()) {
      if (Math.abs(node.audio.currentTime - startPos) > DRIFT_THRESHOLD_SECONDS) {
        node.audio.currentTime = startPos;
      }
    }

    await Promise.all(
      Array.from(nodesRef.current.values()).map((n) => n.audio.play().catch(() => undefined))
    );
    setIsPlaying(true);
  }, [ensureAudioGraph, waitForBufferingGate]);

  const pause = useCallback(() => {
    for (const node of nodesRef.current.values()) {
      node.audio.pause();
    }
    setIsPlaying(false);
  }, []);

  const togglePlay = useCallback(() => {
    if (isPlayingRef.current) {
      pause();
    } else {
      void play();
    }
  }, [pause, play]);

  const seek = useCallback(
    (timeSeconds: number) => {
      const clamped = Math.max(0, Math.min(duration || 0, timeSeconds));
      for (const node of nodesRef.current.values()) {
        node.audio.currentTime = clamped;
      }
      setCurrentTime(clamped);
    },
    [duration]
  );

  // Drift correction & playhead sync loop
  useEffect(() => {
    if (!isPlaying) return;

    const timer = window.setInterval(() => {
      const master =
        nodesRef.current.get("vocals") ?? Array.from(nodesRef.current.values())[0];
      if (!master) return;

      const masterTime = master.audio.currentTime;
      setCurrentTime(masterTime);

      if (master.audio.ended) {
        pause();
        setCurrentTime(0);
        return;
      }

      for (const node of nodesRef.current.values()) {
        if (node === master) continue;
        if (Math.abs(node.audio.currentTime - masterTime) > DRIFT_THRESHOLD_SECONDS) {
          node.audio.currentTime = masterTime;
        }
      }
    }, 100);

    return () => window.clearInterval(timer);
  }, [isPlaying, pause]);

  return {
    isPlaying,
    isBuffering,
    currentTime,
    duration,
    play,
    pause,
    togglePlay,
    seek,
  };
}
