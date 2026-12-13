import { describe, expect, it } from "vitest";
import { computeEffectiveGain, createInitialMixerState } from "../src/hooks/useMixerState";

describe("DAW Solo / Mute Gain Matrix", () => {
  it("returns track volume * masterVolume when nothing is muted or soloed", () => {
    const state = createInitialMixerState();
    state.vocals.volume = 0.8;
    expect(computeEffectiveGain(state, "vocals", 0.5)).toBeCloseTo(0.4);
  });

  it("mutes individual tracks when muted=true", () => {
    const state = createInitialMixerState();
    state.drums.muted = true;
    expect(computeEffectiveGain(state, "drums", 1)).toBe(0);
    expect(computeEffectiveGain(state, "vocals", 1)).toBe(1);
  });

  it("supports multiple simultaneously soloed tracks", () => {
    const state = createInitialMixerState();
    state.vocals.soloed = true;
    state.bass_guitar.soloed = true;

    expect(computeEffectiveGain(state, "vocals", 1)).toBe(1);
    expect(computeEffectiveGain(state, "bass_guitar", 1)).toBe(1);
    expect(computeEffectiveGain(state, "drums", 1)).toBe(0);
    expect(computeEffectiveGain(state, "guitar", 1)).toBe(0);
  });

  it("mutes a soloed track if explicitly muted", () => {
    const state = createInitialMixerState();
    state.vocals.soloed = true;
    state.vocals.muted = true;
    expect(computeEffectiveGain(state, "vocals", 1)).toBe(0);
  });
});
