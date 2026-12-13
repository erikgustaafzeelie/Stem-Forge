import { useCallback, useMemo, useState } from "react";
import type { StemName } from "../api/client";

export interface TrackMixerState {
  volume: number; // 0.0 to 1.0
  muted: boolean;
  soloed: boolean;
}

export type MixerStateMap = Record<StemName, TrackMixerState>;

export const ALL_STEMS: StemName[] = [
  "vocals",
  "backing_vocals",
  "bass_guitar",
  "drums",
  "guitar",
  "synth",
];

export function createInitialMixerState(): MixerStateMap {
  return {
    vocals: { volume: 1, muted: false, soloed: false },
    backing_vocals: { volume: 1, muted: false, soloed: false },
    bass_guitar: { volume: 1, muted: false, soloed: false },
    drums: { volume: 1, muted: false, soloed: false },
    guitar: { volume: 1, muted: false, soloed: false },
    synth: { volume: 1, muted: false, soloed: false },
  };
}

/**
 * Standard DAW solo/mute gain matrix:
 * - If any track is soloed, only soloed tracks that are NOT explicitly muted are audible.
 * - If no track is soloed, any track that is NOT muted is audible.
 */
export function computeEffectiveGain(
  state: MixerStateMap,
  stem: StemName,
  masterVolume: number = 1
): number {
  const track = state[stem];
  if (!track || track.muted) return 0;

  const anySoloed = Object.values(state).some((t) => t.soloed);
  if (anySoloed && !track.soloed) return 0;

  return Math.max(0, Math.min(1, track.volume)) * Math.max(0, Math.min(1, masterVolume));
}

export function useMixerState() {
  const [tracks, setTracks] = useState<MixerStateMap>(createInitialMixerState);
  const [masterVolume, setMasterVolume] = useState<number>(0.9);

  const toggleMute = useCallback((stem: StemName) => {
    setTracks((prev) => ({
      ...prev,
      [stem]: { ...prev[stem], muted: !prev[stem].muted },
    }));
  }, []);

  const toggleSolo = useCallback((stem: StemName) => {
    setTracks((prev) => ({
      ...prev,
      [stem]: { ...prev[stem], soloed: !prev[stem].soloed },
    }));
  }, []);

  const setVolume = useCallback((stem: StemName, volume: number) => {
    const clamped = Math.max(0, Math.min(1, volume));
    setTracks((prev) => ({
      ...prev,
      [stem]: { ...prev[stem], volume: clamped },
    }));
  }, []);

  const resetMixer = useCallback(() => {
    setTracks(createInitialMixerState());
    setMasterVolume(0.9);
  }, []);

  const effectiveGains = useMemo(() => {
    const gains = {} as Record<StemName, number>;
    for (const stem of ALL_STEMS) {
      gains[stem] = computeEffectiveGain(tracks, stem, masterVolume);
    }
    return gains;
  }, [tracks, masterVolume]);

  return {
    tracks,
    masterVolume,
    setMasterVolume,
    toggleMute,
    toggleSolo,
    setVolume,
    resetMixer,
    effectiveGains,
  };
}
