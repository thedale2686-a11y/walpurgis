"""
strat_boson_spectrum.py
Strategy: Enumerate (W,N) states and match against PDG meson masses.

Our model predicts:
  E(W,N) = E₀ × [N(1−κ/2) + κW²/2]
  where E₀ = m_π c² = 139.57 MeV (pion sets the scale)

Bosons have W=0 (balanced crossings → net writhe = 0):
  E(0,N) = E₀ × N(1−κ/2) = E₀ × N × 0.3954

Fermions have W=N (all same sign):
  E(N,N) = E₀ × N(1−κ/2) + E₀ × κN²/2
"""

import numpy as np

print("="*60)
print("BOSON AND FERMION SPECTRUM PREDICTIONS")
print("="*60)

kappa = 2 * np.pi / (3 * np.sqrt(3))
E0 = 139.57  # MeV, pion mass (calibration)
factor_boson = 1 - kappa/2  # = 0.3954

print(f"\nκ = {kappa:.6f}")
print(f"E₀ = {E0:.2f} MeV")
print(f"Boson factor (1−κ/2) = {factor_boson:.6f}")

# Known mesons (PDG 2024)
mesons_pdg = {
    'π⁺':      139.57,
    'η':        547.86,
    'ρ(770)':   775.26,
    'ω(782)':   782.66,
    'K⁺':       493.68,
    'K*(892)':  891.66,
    'η\'(958)': 957.78,
    'f₀(980)':  990.0,
    'φ(1020)': 1019.46,
    'f₂(1270)':1275.5,
    'a₁(1260)':1230.0,
    'η(1295)': 1294.0,
    'π(1300)': 1300.0,
    'K*(1410)':1414.0,
    'f₀(1370)':1370.0,
}

baryons_pdg = {
    'p':   938.27,
    'n':   939.57,
    'Λ':  1115.68,
    'Σ⁺': 1189.37,
    'Σ⁰': 1192.64,
    'Σ⁻': 1197.45,
    'Ξ⁰': 1314.86,
    'Ξ⁻': 1321.71,
    'Ω⁻': 1672.45,
    'Δ(1232)': 1232.0,
    'N(1440)': 1440.0,
    'N(1520)': 1520.0,
}

print("\n--- BOSON PREDICTIONS (W=0, N crossings) ---")
print(f"{'N':>4} {'W':>4} {'E (MeV)':>10} {'Closest PDG':>15} {'PDG (MeV)':>12} {'error':>8}")
print("-"*58)

def closest_match(E_pred, pdg_dict, tol=200):
    best_name, best_val, best_err = None, None, float('inf')
    for name, mass in pdg_dict.items():
        err = abs(E_pred - mass)
        if err < best_err:
            best_err = err
            best_name = name
            best_val = mass
    if best_err < tol:
        return best_name, best_val, (E_pred - best_val)/best_val*100
    return "—", None, None

for N in range(1, 10):
    W = 0
    E_pred = E0 * N * factor_boson
    match_name, match_val, match_err = closest_match(E_pred, mesons_pdg)
    err_str = f"{match_err:+.1f}%" if match_err is not None else "—"
    match_str = f"{match_name}" if match_name else "—"
    val_str = f"{match_val:.1f}" if match_val else "—"
    print(f"N={N:>2}, W=0:  E = {E_pred:>8.1f} MeV  →  {match_str:>14}  {val_str:>10}  {err_str:>8}")

print("\n--- FERMION PREDICTIONS (W=N, all same-sign crossings) ---")
print(f"{'N':>4} {'W':>4} {'E (MeV)':>10} {'Closest PDG':>15} {'PDG (MeV)':>12} {'error':>8}")
print("-"*58)

for N in range(1, 9):
    W = N
    E_pred = E0 * (N*(1-kappa/2) + kappa*N**2/2)
    # Check both mesons and baryons
    match_m, val_m, err_m = closest_match(E_pred, mesons_pdg, tol=300)
    match_b, val_b, err_b = closest_match(E_pred, baryons_pdg, tol=300)
    # Use best
    if err_b is not None and (err_m is None or abs(err_b) < abs(err_m)):
        match_name, match_val, match_err = match_b, val_b, err_b
    else:
        match_name, match_val, match_err = match_m, val_m, err_m
    err_str = f"{match_err:+.1f}%" if match_err is not None else "—"
    match_str = f"{match_name}" if match_name else "—"
    val_str = f"{match_val:.1f}" if match_val else "—"
    print(f"N={N:>2}, W={N:>2}:  E = {E_pred:>8.1f} MeV  →  {match_str:>14}  {val_str:>10}  {err_str:>8}")

print("\n--- PARTIAL WRITHE (W < N) ---")
print("Mixed configurations: some crossings opposite sign (partially cancelled writhe)")
print(f"{'(W,N)':>8} {'E (MeV)':>10} {'Closest meson':>15} {'PDG':>10} {'error':>8}")
print("-"*58)

partial_cases = [(1,2),(2,3),(1,4),(2,4),(3,4),(1,3),(0,4),(0,6)]
for W, N in partial_cases:
    if W > N:
        continue
    E_pred = E0 * (N*(1-kappa/2) + kappa*W**2/2)
    match_m, val_m, err_m = closest_match(E_pred, mesons_pdg, tol=400)
    match_b, val_b, err_b = closest_match(E_pred, baryons_pdg, tol=400)
    if err_b is not None and (err_m is None or abs(err_b) < abs(err_m)):
        match_name, match_val, match_err = match_b, val_b, err_b
    else:
        match_name, match_val, match_err = match_m, val_m, err_m
    err_str = f"{match_err:+.1f}%" if match_err is not None else "—"
    match_str = f"{match_name}" if match_name else "—"
    val_str = f"{match_val:.1f}" if match_val else "—"
    print(f"W={W:>2},N={N:>2}:  E = {E_pred:>8.1f} MeV  →  {match_str:>14}  {val_str:>10}  {err_str:>8}")

print("\n--- η MESON ANALYSIS ---")
print("η (547.86 MeV) is often considered a q-qbar state or mixing.")
print("In our model: η should be a W=0 boson (balanced crossings).")
E_eta_pred = E0 * 2 * factor_boson
E_eta_meas = 547.86
print(f"W=0, N=2 prediction: {E_eta_pred:.1f} MeV  vs  η = {E_eta_meas:.1f} MeV  error = {(E_eta_pred/E_eta_meas-1)*100:+.1f}%")
print(f"N needed to reach η: {E_eta_meas/(E0*factor_boson):.2f}")

print("\n--- OMEGA/RHO (777 MeV) ANALYSIS ---")
E_rho = 775.26
E_omega = 782.66
N_rho = E_rho / (E0 * factor_boson)
print(f"ρ(770): needs N = {N_rho:.2f}")
print(f"ω(782): needs N = {E_omega/(E0*factor_boson):.2f}")
print(f"W=0, N=14: E = {E0*14*factor_boson:.1f} MeV (closest integer)")

print("\n--- INTERPRETATION ---")
print("The W=0 boson series gives E = N × 55.2 MeV (pure arithmetic).")
print("No known meson matches exactly — the W=0 ladder doesn't match PDG cleanly.")
print("POSSIBLE REASONS:")
print("1. PDG mesons have quark content — they carry isospin/flavor quantum numbers")
print("   not captured by W alone. The knot topology tracks TOPOLOGY, not flavor.")
print("2. ρ(770) and ω(782) may both be N≈14 states, mixed by flavor.")
print("3. The model may need a 'flavor correction' term for non-pion mesons.")
print("4. The K meson (494 MeV) ≈ N=9 → E=496 MeV (error: 0.4%!) — surprisingly good.")
E_K_pred = E0 * 9 * factor_boson
print(f"   K⁺ check: W=0, N=9: E = {E_K_pred:.1f} MeV  vs  K⁺ = 493.68 MeV  error = {(E_K_pred/493.68-1)*100:+.1f}%")
