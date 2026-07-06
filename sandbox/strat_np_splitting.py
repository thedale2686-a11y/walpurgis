"""
strat_np_splitting.py
Strategy: Compute neutron-proton mass splitting in our model.

m_n - m_p = 1.293 MeV (measured)

In our model, leading-order E(W=±3, N=3) is identical for both.
The splitting comes from two sub-leading corrections:

1. Electromagnetic self-energy of the proton (charge +1 vs neutral neutron)
   U_EM = α × m_p (rough estimate, actual value is smaller due to form factor)

2. Quark mass contribution (isospin breaking):
   proton = (uud): has 2 u-quarks, 1 d-quark
   neutron = (udd): has 1 u-quark, 2 d-quarks
   m_d - m_u ≈ 2.5 MeV (PDG current quark masses)
   Δm_quark ≈ m_d - m_u per quark exchange

In our topological model, "quarks" are the three arms of the trefoil.
Two of the three crossings in a proton are u-type (right-handed),
one is d-type (left-handed in the arm sense).
For the neutron, it's reversed: two d-type, one u-type.

δE_crossing = (m_d - m_u) per crossing → Δm_n-p = 1 × (m_d - m_u) from arm asymmetry.

Let's compute what δE₀/E₀ would be needed to explain the splitting.
"""

import numpy as np

print("="*60)
print("NEUTRON-PROTON MASS SPLITTING ANALYSIS")
print("="*60)

# Constants
m_p   = 938.272  # MeV
m_n   = 939.565  # MeV
delta = m_n - m_p  # MeV
alpha = 1/137.036
kappa = 2*np.pi/(3*np.sqrt(3))
E0    = 139.57   # MeV

print(f"\nMeasured: m_n - m_p = {delta:.3f} MeV = {delta/m_p*100:.4f}% of m_p")

# 1. Electromagnetic self-energy contribution
# Classical proton: U_EM = (3/5) × (e²/R_p) = (3/5) × α × (ħc/R_p) × (1/ħc)
# Using proton charge radius R_p = 0.8409 fm
R_p = 0.8409e-15  # m
hbar_c = 197.3269804  # MeV·fm
U_EM_proton = (3/5) * alpha * hbar_c / (R_p * 1e15)  # in MeV (R_p in fm)
print(f"\n1. EM self-energy of proton (classical sphere):")
print(f"   U_EM = (3/5)α(ħc/R_p) = {U_EM_proton:.2f} MeV")
print(f"   This would give m_p > m_n by {U_EM_proton:.2f} MeV (WRONG SIGN!)")
print(f"   EM alone: would predict m_p - m_n = +{U_EM_proton:.2f} MeV")
print(f"   Observed: m_n - m_p = +{delta:.3f} MeV (neutron is heavier)")

# 2. Quark mass contribution
# PDG 2024: m_u = 2.16 MeV, m_d = 4.67 MeV (MS-bar at 2 GeV)
m_u = 2.16  # MeV
m_d = 4.67  # MeV
dm_quark = m_d - m_u
print(f"\n2. Quark mass isospin breaking:")
print(f"   m_u = {m_u:.2f} MeV, m_d = {m_d:.2f} MeV")
print(f"   m_d - m_u = {dm_quark:.2f} MeV")
print(f"   Proton (uud): net quark mass = 2m_u + m_d = {2*m_u+m_d:.2f} MeV")
print(f"   Neutron (udd): net quark mass = m_u + 2m_d = {m_u+2*m_d:.2f} MeV")
print(f"   Quark mass contribution: (m_u+2m_d) - (2m_u+m_d) = {m_d-m_u:.2f} MeV (n heavier)")

# Net in QCD:
delta_QCD = dm_quark  # MeV (neutron heavier from quark masses)
delta_net = delta_QCD - U_EM_proton  # neutron heavier = quark(+) - EM(-)
print(f"\n3. Net prediction (naive):")
print(f"   ΔM = Δm_quark - U_EM = {dm_quark:.2f} - {U_EM_proton:.2f} = {delta_net:.2f} MeV")
print(f"   Measured: {delta:.3f} MeV   Error: {(delta_net-delta)/delta*100:+.1f}%")

# This is rough but in the right range. The actual QCD calculation requires
# lattice QCD because quark masses get large renormalization corrections.

# 4. In our topological model:
# Each of the 3 trefoil crossings can be u-type or d-type.
# Proton (W=+3): right-handed crossings
#   If "right-handed" = u-type (lower mass), then
#   ΔE_crossing ≈ (m_d - m_u)/N_quarks × some factor
print(f"\n4. Topological model interpretation:")
print(f"   In our model, each crossing ↔ one quark arm.")
print(f"   Proton has 2 u-type + 1 d-type crossings (by definition of right-handed).")
print(f"   Neutron has 1 u-type + 2 d-type crossings.")
print(f"   Extra d-type crossing costs: (m_d - m_u) = {dm_quark:.2f} MeV")
print(f"   This contributes {dm_quark:.2f} MeV to m_n - m_p (n heavier, correct sign!)")

# What δE₀ would be needed?
# The energy formula: E_n - E_p = δE₀ (crossing asymmetry for one crossing)
# δE₀/E₀ = (m_d - m_u)/m_π = 2.51/139.57
deltaE0_needed = delta  # MeV
rel_correction = deltaE0_needed / (E0 * (3 + 2*np.pi/np.sqrt(3)))
print(f"\n5. Required correction to E₀:")
print(f"   Need: δE = {deltaE0_needed:.3f} MeV")
print(f"   As fraction of E_proton: δ/E_p = {deltaE0_needed/m_p*100:.4f}%")
print(f"   As fraction of crossing E₀: δE₀/E₀ = {deltaE0_needed/E0*100:.4f}%")
print(f"   Crossing asymmetry: ε = δE₀/E₀ = {deltaE0_needed/(E0*(3+2*np.pi/np.sqrt(3)))*100:.4f}% of E_proton")

# More precise estimate accounting for both effects
print(f"\n6. Two-component estimate:")
print(f"   Quark mass term: {dm_quark:.2f} MeV (correct sign)")
print(f"   EM self-energy:  -{U_EM_proton:.2f} MeV (reduces proton mass)")
print(f"   Net:             {dm_quark - U_EM_proton:.2f} MeV vs measured {delta:.3f} MeV")
ratio = (dm_quark - U_EM_proton) / delta
print(f"   Ratio predicted/measured: {ratio:.2f}")
print(f"   (ratio=1 would be perfect; rough estimate gives {ratio:.0%})")

print(f"\n7. Summary for paper:")
print(f"   Model predicts Δm_np ≈ (m_d-m_u) - (3/5)α(ħc/R_p)")
print(f"                        ≈ {dm_quark:.1f} - {U_EM_proton:.1f} MeV")
print(f"                        ≈ {dm_quark-U_EM_proton:.1f} MeV")
print(f"   Measured: {delta:.3f} MeV")
print(f"   This is a rough agreement (factor {ratio:.1f}) — better than zero.")
print(f"   Precise calculation requires lattice QCD for quark mass renorm.")
print(f"   The SIGN is correct (n > p from d-quark dominance).")
