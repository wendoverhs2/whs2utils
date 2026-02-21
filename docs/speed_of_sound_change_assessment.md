# Speed of Sound Change Assessment

## Question

> This model is inherited and I don't understand it well enough to make significant changes. We've been advised that the model should be taking account of the speed of the sound - i.e. the delay between emission at the source and reaching the receptor. Please can you do an assessment of what code changes would be required to make this change and how they could be tested. If possible, I want a feeling for your confidence around the robustness of the changes and how much the model can be relied upon.

---

## Assessment

### What the model currently does

The core calculation loop in `noiserun.py:runscenario()` works over **train positions**, not time instants at the receptor. For each sector position of the train front (`tpos`), it calls `getNoise()` → `getNoise2()` which computes noise as if sound propagates instantaneously. The `timing` field records when the train is at that position, but it feeds only into the output CSV — it plays no role in the acoustic calculation.

Three effects arise from ignoring speed of sound:

---

### Effect A — Sector arrival-time conflation (the structural issue)

The model's `getNoise()` function sums noise contributions from all train sectors simultaneously — as if they all arrive at the receptor at the same instant. In reality, each sector is at a different distance from the receptor, so their noise arrives at different times.

For a 200 m train with the far end 300 m away and the near end 100 m away, the arrival-time difference is `(300−100)/343 ≈ 0.6 s`. During that 0.6 s at 360 km/h, the train moves ~58 m (nearly 5 sector lengths at 12.5 m/sector). The model is therefore conflating noise contributions that would actually arrive at the receptor at materially different times, when the train is in materially different positions.

This is the most structurally significant effect, and it aligns most closely with the advisor's language about "the delay between emission at the source and reaching the receptor." Correcting it would require reworking the iteration in `getNoise()` from a spatial loop (over train sectors at a given instant) to a time-domain loop (what noise arrives at the receptor at each instant, accounting for propagation delay from each sector's emission position). This is a substantial architectural change.

---

### Effect B — Doppler amplitude correction

When a source moves toward a receiver at speed v, the received pressure amplitude is boosted. The correction in dB is:

```
ΔL = 20 × log10( c / (c ± v × cos θ) )
```

where c = 343 m/s, θ is the angle between the train's velocity and the source-to-receptor direction, and the sign is − when approaching, + when receding.

At **360 km/h** (100 m/s, Mach 0.29):

| Geometry | Correction |
|---|---|
| Train heading directly toward receptor | +3.0 dB |
| Train passing at 90° | 0 dB |
| Train heading directly away | −2.2 dB |

For typical HS2 scenarios — receptors off to the side of the track — the angle at the moment of peak noise is well away from 0°, so the effective correction at the peak will be smaller than 3 dB, but still likely in the **1–2 dB range**, which is material for noise assessment.

This is a self-contained correction that could be applied without the structural rework described in Effect A. However, it should be noted that most standard railway noise prediction methods (e.g. CNOSSOS-EU, CRN) do **not** include explicit Doppler corrections — they are calibrated against measured passby data that inherently includes the effect. If this model's source levels were originally calibrated the same way, adding an explicit Doppler correction could result in double-counting.

---

### Effect C — Propagation delay on reception timing

Noise emitted at position x arrives at the receptor `d(x)/c` seconds later — at 343 m/s, a receptor 100 m away adds a 0.29 s delay. During that delay, the train moves ~28 m at 360 km/h. This:

- Shifts when the peak noise is *received* relative to when it is *emitted* — the train has already passed the closest-approach point when the peak arrives
- Compresses the duration of the noise event for approaching trains (Doppler time compression) and stretches it for receding trains

This does not change the **level** at each emission point, but it means `timing` in the results is the emission time, not the reception time, and `sumspl` (which proxies for integrated exposure) is summed in emission-time increments, not reception-time increments.

---

### Effect D — Retarded-position barrier interaction

The barrier attenuation calculation in `getNoise2()` uses barrier heights (`bht`) and positions (`bpos`) based on where the source *currently* is. With propagation delay, the source was at a slightly different position when it emitted the noise now arriving at the receptor. For sectors near barrier edges — where barrier height changes abruptly between adjacent sectors — this could shift which barrier height applies to a given noise contribution.

---

### Where the code changes would go

**Change 1 (Effect A) — Rework `getNoise()` to a time-domain iteration**

This is the most important but also the most invasive change. Currently `getNoise()` loops over train sectors and sums their contributions for a given train position. To properly account for propagation delay, the function would need to determine, for each receptor time instant, which train position each sector was at when it emitted the noise now arriving. This means solving for the retarded emission time per sector: `t_emit = t_recv − d(x_emit)/c`.

This would require restructuring the outer loop in `runscenario()` to iterate over reception time instants rather than train positions, and having `getNoise()` work backwards from each reception time to find the emission positions. The barrier lookup, porous portal check, and all attenuation calculations would then use the retarded position.

**Change 2 (Effect B) — Doppler level correction in `noisecalc.py:getNoise2()`**

If the structural rework of Change 1 is out of scope, a Doppler amplitude correction can be added independently. After the existing `angle` is recomputed at line 78 (adjusted for `toffset`), add a Doppler correction term applied in the `for key, sval in s.items()` loop, alongside `attnd`, `attna`, `attng`, `attnb`.

In the model's coordinate system (x along track, y perpendicular), the Doppler factor depends on direction:

- **Northbound** (train moving in +x): `Doppler factor = c / (c + v × sin(angle))`
- **Southbound** (train moving in −x): `Doppler factor = c / (c − v × sin(angle))`

A note of caution: the `angle` variable in `getNoise2()` is recomputed at line 78 after adjusting for `toffset` — it differs from the `angle` passed into the function from `getNoise()`. The Doppler correction should use the post-adjustment angle (since it represents the actual geometric relationship after accounting for track offset), but this needs explicit verification against a reference geometry.

**Change 3 (Effect C) — Reception timing in `noiserun.py:runscenario()`**

Add `d/c` (propagation delay) to the `timing` calculation, so the output CSV records when noise arrives at the receptor rather than when it is emitted. This is a low-risk output-only change that does not affect acoustic levels.

**Change 4 (Effect B+C) — `sumspl` weighting**

If the Doppler amplitude correction is applied but the structural rework is not, then `sumspl` (the sum of SPL over all sector positions) should also be weighted by the Doppler time-compression factor `1/Doppler_factor`. Without this, energy is overcounted for approaching segments and undercounted for receding ones. For `maxdb` (LpAFmax) this doesn't arise; for `sumspl` as a proxy for integrated exposure it does.

---

### Clarification needed from the advisor

Before proceeding, it would be worth clarifying what the advisor specifically intends. The phrase "delay between emission at the source and reaching the receptor" could mean:

1. **The structural sector-conflation issue (Effect A)** — the model sums noise from sectors at different distances as if it all arrives simultaneously
2. **A Doppler amplitude correction (Effect B)** — adjusting received levels for source motion
3. **Correcting the timing axis in the output (Effect C)** — so the results reflect when noise is received, not when it is emitted
4. **Something specific to how the results are being used downstream** — e.g. if the output is being used to construct a time-history plot, the x-axis may be wrong

The answer determines whether this is a contained formula addition (Effects B/C, days of work) or a significant architectural rework (Effect A, weeks of work with substantial validation effort).

---

### The `fact400` factor

The unexplained `fact400 = 2` factor in `getNoise2()` (applied when `tlen == 400`) affects per-sector energy apportionment for rolling and startup noise. Its purpose is uncertain but it appears to relate to train configuration (400 m trains having two units with two sets of equipment), not to propagation effects. It should not be confused with or treated as a partial speed-of-sound correction.

---

### Testing strategy

There is currently **no test suite**. The approach to verifying any changes would be:

1. **Establish a regression baseline first**: Run the model as-is with the current CSV data and save the output CSVs. These become the reference for detecting unintended changes.

2. **Test the Doppler correction in isolation**: If implementing Change 2, write the correction as a pure function `doppler_correction(speed_mps, angle, dirn) → dB` and unit-test it independently of the rest of the model. Verify that:
   - At 90° angle (directly perpendicular), correction = 0 dB
   - At negative angle (approaching), correction is positive (+1–3 dB)
   - At positive angle (receding), correction is negative
   - Swapping direction (`dirn`) flips the sign symmetrically

3. **Before/after comparison**: Run the full model with a realistic case and compare results before and after. The `db` column for each sector should shift systematically: earlier sectors (approaching) should increase, later sectors (receding) should decrease. The peak should shift to an earlier sector.

4. **Symmetry check**: For a receptor equidistant from the start and end of the route, northbound and southbound runs should give consistent `sumspl` values (approximately — within rounding). Currently they likely differ slightly due to source placement asymmetry (aero at front, panto at rear); after any correction the difference should follow a predictable pattern.

---

### Confidence assessment

**Confidence in the Doppler formula being correct: Medium**

The formula is standard physics and the coordinate system interpretation is broadly clear from the code. The main risks are: the sign convention for `dirn` (southbound geometry needs verifying against a reference case), the choice of which `angle` to use (pre- or post-toffset adjustment in `getNoise2()`), and potential double-counting if the model's source levels were originally calibrated against measured data that already includes Doppler effects.

**Confidence in the structural rework (Effect A) being correct: Low**

Restructuring the iteration from spatial to time-domain is a significant change that touches the core calculation loop. Without tests, and given the model was ported from JavaScript with several noted discrepancies (see ⚠️ comments throughout `noisecalc.py`), the risk of introducing subtle errors is high.

**Confidence in any change being safe to introduce: Low-to-Medium**

There is no regression test suite. Some logic is unexplained (the `fact400` factor, some `tadj` formulations are not referenced to the source spec). Any change risks silently altering results in ways that are hard to detect without reference outputs to compare against.

**Confidence in the overall model: Low-to-Medium**

There is no evidence in the codebase of validation against field measurements. The model is described as a port from a JavaScript file with ChatGPT assistance, several behaviours are flagged as "not clear" or "JS commented-out alternatives", and the sensitivity analysis (`noisesensitivity.py`) covers parameter uncertainty well but does not address whether the model structure itself is correct.

**Practical upshot**

The speed-of-sound effects at these speeds are real and material. The Doppler amplitude correction alone could be 1–2 dB at the peak for typical off-axis geometries; the sector arrival-time conflation could be more significant still. However, given the absence of tests and the uncertainty in the underlying model, any changes should be preceded by establishing a regression baseline. The scope of the change depends critically on what the advisor intended — clarifying this before starting implementation could save significant wasted effort.
