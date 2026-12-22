/**
 * Visualizer quality tiers — pure logic, no three.js and no DOM, so
 * the tier math can be unit-tested outside the browser.
 *
 * Quality is MANUAL (the user's call, Dec 22, 2026): the visualizer
 * starts on the 'low' tier on every machine — no hardware detection,
 * no live-FPS governor, no automatic switching, ever. The user can
 * raise (or lower) the tier in Settings → Interface and the choice
 * persists; a tier only ever changes when the user changes it.
 *
 * The 'high' tier still reproduces the pre-adaptive experience value
 * for value (the old width-based pixel-ratio rule, shadows on
 * desktop, 128 sphere segments, 60fps, post-processing on) for users
 * who pick it. Lower tiers only make the same scene cheaper to
 * render; the visual identity (geometry, shaders, colors, motion)
 * never changes.
 *
 * The particle layer is OFF BY DEFAULT on every tier (the user's
 * call, Dec 16, 2026 — the orb and rings look better without it): a
 * fresh install shows no particles on Low, Medium or High. The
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
/**
 * The quality setting is simply one of the tiers — there is no
 * 'auto' mode anymore (removed Dec 22, 2026). Kept as a named type
 * because the app state and the visualizer element both use it.
 */
export type VisualizerQualityMode = VisualizerQualityTier;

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
