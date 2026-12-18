/**
 * Adaptive visualizer quality — pure logic, no three.js and no DOM, so
 * the tier math can be unit-tested outside the browser.
 *
 * The rule the user set (Dec 16, 2026): on hardware that can handle it the
 * visualizer stays EXACTLY the current experience — same orb, same
 * rings, same colors, same motion. The 'high' tier below therefore
 * reproduces the pre-adaptive parameters value for value (the old
 * width-based pixel-ratio rule, shadows on desktop, 128 sphere
 * segments, 60fps, post-processing on). Weaker tiers only make the
 * same scene cheaper to render; the visual identity (geometry,
 * shaders, colors, motion) never changes.
 *
 * The particle layer is OFF BY DEFAULT on every tier (the user's call,
 * Dec 16, 2026 — the orb and rings look better without it): a fresh
 * install shows no particles in Auto, High, Medium or Low. The
 * Settings → Interface "Visualizer particles" toggle turns the layer
 * on, and the choice persists. `particleFraction` below only scales
 * the field's density when the layer is on.
 */

/**
 * Whether the visualizer's particle layer starts on. False: off by
 * default everywhere; the user opts in via Settings → Interface.
 */
export const PARTICLES_ON_BY_DEFAULT = false;

export type VisualizerQualityTier = 'high' | 'medium' | 'low';
export type VisualizerQualityMode = 'auto' | VisualizerQualityTier;

export interface TierParams {
  pixelRatio: number;
  shadows: boolean;
  sphereSegments: number;
  fpsCap: number;
  postProcessing: boolean;
  /** Particle-field density — applies only when the user has turned
   * the particle layer on (it is off by default on every tier). */
  particleFraction: number;
}

export const TIER_ORDER: VisualizerQualityTier[] = ['low', 'medium', 'high'];

/**
 * Rendering parameters for a tier at a given viewport width.
 * `basePixelRatio` is the legacy rule (see computePixelRatio in
 * visual-3d.tsx): 1.0 on phones and very wide screens, else dpr ≤ 2.
 */
export function tierParams(
  tier: VisualizerQualityTier,
  width: number,
  basePixelRatio: number,
): TierParams {
  const phone = width <= 768;
  switch (tier) {
    case 'high':
      // Byte-for-byte the pre-adaptive experience.
      return {
        pixelRatio: basePixelRatio,
        shadows: width > 768,
        sphereSegments: phone ? 64 : 128,
        fpsCap: phone ? 30 : 60,
        postProcessing: true,
        particleFraction: 1,
      };
    case 'medium':
      return {
        pixelRatio: Math.min(basePixelRatio, 1.25),
        shadows: false,
        sphereSegments: phone ? 64 : 96,
        fpsCap: phone ? 30 : 45,
        postProcessing: true,
        particleFraction: phone ? 1 : 0.75,
      };
    case 'low':
      return {
        pixelRatio: 1.0,
        shadows: false,
        sphereSegments: 64,
        fpsCap: 30,
        postProcessing: false,
        particleFraction: 0.5,
      };
  }
}

export interface CapabilitySignals {
  width: number;
  /** UNMASKED_RENDERER_WEBGL string, '' when unavailable. */
  rendererInfo: string;
  /** navigator.hardwareConcurrency, 0 when unknown. */
  hardwareConcurrency: number;
  /** navigator.deviceMemory in GB, 0 when unknown. */
  deviceMemoryGB: number;
  mobileUserAgent: boolean;
}

// Renderers that mean "no real GPU" — the scene should start cheap.
const SOFTWARE_RENDERER =
  /swiftshader|llvmpipe|softpipe|software rasterizer|microsoft basic render/i;

/**
 * Pick the starting tier from hardware signals. This is also the
 * ceiling the FPS governor may step back up to in Auto mode: a machine
 * detected as weak never gets promoted past what it was detected as.
 */
export function detectCapabilityTier(s: CapabilitySignals): VisualizerQualityTier {
  if (SOFTWARE_RENDERER.test(s.rendererInfo)) return 'low';
  if (s.width <= 768 || s.mobileUserAgent) return 'medium';
  if (
    (s.hardwareConcurrency > 0 && s.hardwareConcurrency <= 4) ||
    (s.deviceMemoryGB > 0 && s.deviceMemoryGB <= 4)
  ) {
    return 'medium';
  }
  return 'high';
}

/**
 * Live-FPS governor for Auto mode. Feed it one measured average FPS
 * per sampling window (the visualizer uses ~2.5s windows); it returns
 * the new tier when a change is warranted, else null.
 *
 * Step down fast when frames sag (the user feels lag immediately),
 * step up slowly and only when the current tier is being hit
 * consistently — that means real headroom, and the detected capability
 * tier caps how far up it may go. A cooldown between changes plus the
 * multi-window requirement for stepping up prevents oscillation.
 */
export class FpsQualityGovernor {
  private tier: VisualizerQualityTier;
  private readonly ceiling: VisualizerQualityTier;
  private lastChangeAt = 0;
  private hasChanged = false;
  private upWindows = 0;

  constructor(initialTier: VisualizerQualityTier, ceiling: VisualizerQualityTier) {
    this.tier = initialTier;
    this.ceiling = ceiling;
  }

  get currentTier(): VisualizerQualityTier {
    return this.tier;
  }

  sample(fps: number, capFps: number, nowMs: number): VisualizerQualityTier | null {
    const idx = TIER_ORDER.indexOf(this.tier);
    // The first change may happen right away (a genuinely weak machine
    // should not have to suffer five seconds of lag first); after that,
    // changes are rate-limited by the cooldown.
    const cooledDown = !this.hasChanged || nowMs - this.lastChangeAt >= 5000;

    if (fps < capFps * 0.8) {
      this.upWindows = 0;
      if (idx > 0 && cooledDown) {
        this.tier = TIER_ORDER[idx - 1];
        this.lastChangeAt = nowMs;
        this.hasChanged = true;
        return this.tier;
      }
      return null;
    }

    if (fps >= capFps - 2) {
      this.upWindows++;
      const ceilingIdx = TIER_ORDER.indexOf(this.ceiling);
      if (this.upWindows >= 3 && idx < ceilingIdx && cooledDown) {
        this.tier = TIER_ORDER[idx + 1];
        this.lastChangeAt = nowMs;
        this.hasChanged = true;
        this.upWindows = 0;
        return this.tier;
      }
    } else {
      this.upWindows = 0;
    }
    return null;
  }
}
