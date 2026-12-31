# Cycle audit

## Scope and units

Use signed heats into the cycle and work out in kJ/kg, reservoir K and separate energy and entropy tolerances. Select engine or refrigerator.

Signed heat into cycle and work out, kJ per kg. Optional closed component states in flow order with one reference from BYO CoolProp. Effective reservoir temperatures and omitted flows limit the balance.

## Calculation

Test |ΣQ − W| and Sgen = −ΣQ/T ≥ −atol_kj_kg_k. Use η = W/ΣQ⁺ or COP = ΣQ⁺/(−W). Optional cyclic component arrays h, s, flow ratios r and work give residual Qᵢ − Wᵢ − rᵢΔh and generation rᵢΔs − Qᵢ/Tᵢ in kJ/kg and kJ/(kg K).

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. Taking 100 kJ/kg at 600 K and rejecting 50 at 300 K with work 50 gives η = 0.5 and zero entropy generation. Repeat with [the altered input](../assets/bad.json). Rejecting 40 and delivering 60 closes energy but produces −0.03333 kJ/(kg K). Expect `negative_entropy_generation`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Use one CoolProp reference and phase convention across states. Convert PropsSI enthalpy and entropy from J to kJ per kg before comparing. Keep `coolprop` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
