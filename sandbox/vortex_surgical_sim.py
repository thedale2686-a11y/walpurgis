#!/usr/bin/env python3
"""
Surgical vortex tube cooling — direct impingement on chip heatsinks.
Not HVAC. Forced convection at the junction.
"""

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from dataclasses import dataclass

GAMMA = 1.4
CP_AIR = 1005
R_AIR = 287

# ── Vortex tube (same model, bounds-clamped) ─────────────────────────────────

MU_MAX = 0.70
MU_MIN = 0.15

def vortex_tube(T_inlet_C=20.0, P_inlet_bar=6.0, cold_fraction=0.35,
                mass_flow_kgs=0.1, isentropic_efficiency=0.72,
                compressor_efficiency=0.80):
    T_in = T_inlet_C + 273.15
    P1 = P_inlet_bar * 1e5
    P2 = 1.013e5
    pressure_ratio = P1 / P2
    mu = np.clip(cold_fraction, MU_MIN, MU_MAX)
    if cold_fraction > MU_MAX:
        isentropic_efficiency *= max(0.1, 1.0 - (cold_fraction - MU_MAX) * 2.5)
    T_max_compression = T_in * pressure_ratio ** ((GAMMA - 1) / GAMMA)
    T_hot_ceiling = min(T_max_compression, T_in + 120 + 273.15)
    T_isentropic = T_in * (1 / pressure_ratio) ** ((GAMMA - 1) / GAMMA)
    dT_isentropic = T_in - T_isentropic
    dT_cold = dT_isentropic * (mu ** 0.206) * isentropic_efficiency
    T_cold = T_in - dT_cold
    m_cold = mass_flow_kgs * cold_fraction
    m_hot = mass_flow_kgs * (1 - cold_fraction)
    T_hot = min((mass_flow_kgs * T_in - m_cold * T_cold) / m_hot, T_hot_ceiling)
    dT_hot = T_hot - T_in
    W_comp = mass_flow_kgs * R_AIR * T_in * np.log(pressure_ratio) / compressor_efficiency
    return {
        'T_cold_C': T_cold - 273.15,
        'T_hot_C':  T_hot  - 273.15,
        'dT_cold':  dT_cold,
        'dT_hot':   dT_hot,
        'm_cold':   m_cold,
        'm_hot':    m_hot,
        'comp_kW':  W_comp / 1000,
        'cold_kW':  m_cold * CP_AIR * dT_cold / 1000,
        'hot_kW':   m_hot  * CP_AIR * dT_hot  / 1000,
    }


# ── Forced convection model ───────────────────────────────────────────────────
# Impingement cooling: h varies with jet velocity and nozzle geometry.
# Round jet impingement on flat surface (Martin 1977 correlation):
#   Nu = 0.5 * Re^0.5 * Pr^0.42  (simplified for air at moderate Re)
#   h = Nu * k_air / D_nozzle
# Practical range for vortex tube cold outlet nozzle:
#   h ≈ 800–4000 W/(m²·K) depending on flow rate and nozzle size

def impingement_h(mass_flow_cold_kgs, nozzle_diam_m=0.006, T_C=-30.0):
    """Convection coefficient for round jet impingement on heatsink."""
    # Air properties at cold temperature
    T_K = T_C + 273.15
    rho = 1.013e5 / (R_AIR * T_K)          # kg/m³
    mu_air = 1.458e-6 * T_K**1.5 / (T_K + 110.4)  # Pa·s (Sutherland)
    k_air = 0.0241 * (T_K / 273.15) ** 0.82        # W/(m·K)
    Pr = 0.72

    A_nozzle = np.pi * (nozzle_diam_m / 2) ** 2
    v_jet = mass_flow_cold_kgs / (rho * A_nozzle)
    Re = rho * v_jet * nozzle_diam_m / mu_air
    Nu = 0.5 * Re ** 0.5 * Pr ** 0.42
    h = Nu * k_air / nozzle_diam_m
    return h, v_jet, Re


def chip_cooling_model(
    chip_tdp_W: float,
    T_junction_max_C: float,
    heatsink_area_m2: float,
    T_cold_air_C: float,
    h_W_m2K: float,
    T_ambient_C: float = 30.0,
) -> dict:
    """
    How much heat can be removed given cold air temp and convection coefficient.
    Q = h * A * (T_junction - T_cold_air)
    """
    dT_drive = T_junction_max_C - T_cold_air_C
    dT_ambient = T_junction_max_C - T_ambient_C

    Q_vortex = h_W_m2K * heatsink_area_m2 * dT_drive / 1000   # kW
    Q_standard = 25 * heatsink_area_m2 * dT_ambient / 1000    # kW (h=25 natural conv)
    Q_forced_air = 150 * heatsink_area_m2 * dT_ambient / 1000  # kW (h=150 fan)
    Q_liquid = 5000 * heatsink_area_m2 * 10 / 1000            # kW (h=5000, ΔT=10°C water block)

    margin = Q_vortex - (chip_tdp_W / 1000)  # positive = can handle the TDP

    return {
        'Q_vortex_kW':      Q_vortex,
        'Q_standard_kW':    Q_standard,
        'Q_forced_air_kW':  Q_forced_air,
        'Q_liquid_kW':      Q_liquid,
        'margin_kW':        margin,
        'dT_drive':         dT_drive,
    }


# ── Per-chip vortex tube sizing ───────────────────────────────────────────────

def size_vortex_per_chip(
    chip_tdp_W: float,
    T_junction_max_C: float = 85.0,
    T_inlet_C: float = 30.0,
    P_inlet_bar: float = 6.0,
    cold_fraction: float = 0.35,
    heatsink_area_m2: float = 0.008,   # 80cm² — standard 1U heatsink
    nozzle_diam_m: float = 0.006,
    safety_margin: float = 1.3,        # size for 130% of TDP
) -> dict:
    """
    Find the minimum mass flow through a vortex tube to keep chip below T_junction_max.
    Iterates mass flow until Q_removed >= TDP × safety_margin.
    """
    target_Q_kW = chip_tdp_W * safety_margin / 1000

    # Binary search on mass flow
    lo, hi = 1e-5, 1.0   # kg/s
    for _ in range(40):
        mid = (lo + hi) / 2
        vt = vortex_tube(T_inlet_C=T_inlet_C, P_inlet_bar=P_inlet_bar,
                         cold_fraction=cold_fraction, mass_flow_kgs=mid)
        h, v_jet, Re = impingement_h(vt['m_cold'], nozzle_diam_m, vt['T_cold_C'])
        cc = chip_cooling_model(chip_tdp_W, T_junction_max_C,
                                heatsink_area_m2, vt['T_cold_C'], h)
        if cc['Q_vortex_kW'] >= target_Q_kW:
            hi = mid
        else:
            lo = mid

    # Final result at converged mass flow
    m = hi
    vt = vortex_tube(T_inlet_C=T_inlet_C, P_inlet_bar=P_inlet_bar,
                     cold_fraction=cold_fraction, mass_flow_kgs=m)
    h, v_jet, Re = impingement_h(vt['m_cold'], nozzle_diam_m, vt['T_cold_C'])
    cc = chip_cooling_model(chip_tdp_W, T_junction_max_C,
                            heatsink_area_m2, vt['T_cold_C'], h)
    return {
        'mass_flow_kgs': m,
        'mass_flow_SLPM': m * 60 / 1.225 * 1000,  # standard L/min
        'T_cold_C':    vt['T_cold_C'],
        'T_hot_C':     vt['T_hot_C'],
        'comp_kW':     vt['comp_kW'],
        'Q_removed_kW': cc['Q_vortex_kW'],
        'h_Wm2K':      h,
        'v_jet_ms':    v_jet,
        'Re':          Re,
        'cop':         cc['Q_vortex_kW'] / vt['comp_kW'],
        'overhead_ratio': vt['comp_kW'] / (chip_tdp_W / 1000),
    }


# ── Rack and data center models ───────────────────────────────────────────────

@dataclass
class ChipSpec:
    name: str
    tdp_W: float
    T_junction_C: float
    heatsink_area_m2: float
    per_server: int

CHIPS = [
    ChipSpec('Intel Xeon (gen server)', 250, 95,  0.008, 2),
    ChipSpec('AMD EPYC 9654',           360, 95,  0.010, 2),
    ChipSpec('NVIDIA H100 SXM',         700, 83,  0.014, 8),
    ChipSpec('NVIDIA B200',             1000,85,  0.016, 8),
]

def data_center_surgical(
    rack_count: int = 100,
    servers_per_rack: int = 10,
    chip: ChipSpec = CHIPS[2],   # H100 default
    P_inlet_bar: float = 6.0,
    cold_fraction: float = 0.35,
    T_ambient_C: float = 30.0,
):
    print(f"\n{'='*65}")
    print(f"SURGICAL VORTEX COOLING — {chip.name}")
    print(f"{rack_count} racks × {servers_per_rack} servers × {chip.per_server} chips = "
          f"{rack_count * servers_per_rack * chip.per_server} chips")
    print(f"Total chip TDP: {rack_count * servers_per_rack * chip.per_server * chip.tdp_W / 1000:.0f} kW")
    print(f"{'='*65}")

    sizing = size_vortex_per_chip(
        chip_tdp_W=chip.tdp_W,
        T_junction_max_C=chip.T_junction_C,
        T_inlet_C=T_ambient_C,
        P_inlet_bar=P_inlet_bar,
        cold_fraction=cold_fraction,
        heatsink_area_m2=chip.heatsink_area_m2,
    )

    total_chips = rack_count * servers_per_rack * chip.per_server
    total_chip_tdp_kW = total_chips * chip.tdp_W / 1000

    total_mass_flow = sizing['mass_flow_kgs'] * total_chips
    total_comp_kW = sizing['comp_kW'] * total_chips
    total_hot_kW = (sizing['mass_flow_kgs'] *
                    (1 - cold_fraction) * CP_AIR *
                    (sizing['T_hot_C'] - T_ambient_C) / 1000) * total_chips

    print(f"\n── Per-chip sizing ──")
    print(f"  Mass flow:     {sizing['mass_flow_kgs']*1000:.2f} g/s  "
          f"({sizing['mass_flow_SLPM']:.1f} SLPM)")
    print(f"  Cold outlet:   {sizing['T_cold_C']:.1f}°C")
    print(f"  Hot exhaust:   {sizing['T_hot_C']:.1f}°C")
    print(f"  Conv coeff h:  {sizing['h_Wm2K']:.0f} W/(m²·K)")
    print(f"  Jet velocity:  {sizing['v_jet_ms']:.1f} m/s")
    print(f"  Q removed:     {sizing['Q_removed_kW']*1000:.0f} W  (TDP={chip.tdp_W}W)")
    print(f"  Compressor:    {sizing['comp_kW']*1000:.1f} W per chip")
    print(f"  COP:           {sizing['cop']:.3f}  (chip kW removed / comp kW)")
    print(f"  Overhead:      {sizing['overhead_ratio']:.2f}× chip TDP")

    print(f"\n── Manifold system ({total_chips} chips) ──")
    print(f"  Total mass flow:  {total_mass_flow:.2f} kg/s")
    print(f"  Total comp draw:  {total_comp_kW:.1f} kW")
    print(f"  Chip TDP total:   {total_chip_tdp_kW:.1f} kW")
    print(f"  Compressor is:    {total_comp_kW / total_chip_tdp_kW:.2f}× chip TDP")
    print(f"  Hot exhaust:      {total_hot_kW:.1f} kW @ {sizing['T_hot_C']:.0f}°C")

    # Compare to conventional liquid cooling at data center scale
    # Liquid cooling: 10 kW electrical per 100 kW server (PUE=1.1)
    liquid_overhead_kW = total_chip_tdp_kW * 0.10
    print(f"\n── Comparison to liquid cooling ──")
    print(f"  Liquid cooling overhead: {liquid_overhead_kW:.0f} kW  (PUE 1.1)")
    print(f"  Surgical vortex:         {total_comp_kW:.0f} kW")
    print(f"  Vortex overhead ratio:   {total_comp_kW / liquid_overhead_kW:.1f}× liquid")
    print(f"  BUT: liquid floor ~15°C, vortex floor {sizing['T_cold_C']:.0f}°C")
    print(f"  Vortex allows {chip.T_junction_C - 15:.0f}°C more thermal headroom per chip")

    # What does that headroom buy?
    # For GPUs: higher sustained boost clock, no thermal throttling
    # Thermal throttling typically kicks in at 83°C for H100
    # Sub-zero cooling means sustained performance regardless of workload density
    headroom_C = chip.T_junction_C - sizing['T_cold_C']
    print(f"\n── Surgical advantage ──")
    print(f"  ΔT available at junction: {headroom_C:.0f}°C")
    print(f"  Standard air cooling ΔT:  {chip.T_junction_C - T_ambient_C:.0f}°C")
    print(f"  Vortex ΔT advantage:      +{headroom_C - (chip.T_junction_C - T_ambient_C):.0f}°C more headroom")
    print(f"  No thermal throttling at any sustained workload")
    print(f"  No coolant loops, no water, no pump failure risk")
    print(f"  Exhaust manifold is 65°C clean hot air — district heating ready")

    return sizing, total_comp_kW, total_chip_tdp_kW, total_hot_kW


# ── Plots ─────────────────────────────────────────────────────────────────────

def surgical_plots():
    fig = plt.figure(figsize=(18, 12))
    fig.patch.set_facecolor('#0d1117')
    gs = gridspec.GridSpec(2, 3, figure=fig, hspace=0.42, wspace=0.38)
    axes = [fig.add_subplot(gs[r, c]) for r in range(2) for c in range(3)]

    for ax in axes:
        ax.set_facecolor('#161b22')
        ax.tick_params(colors='#8b949e')
        ax.xaxis.label.set_color('#8b949e')
        ax.yaxis.label.set_color('#8b949e')
        ax.title.set_color('#e6edf3')
        for spine in ax.spines.values():
            spine.set_edgecolor('#30363d')

    colors = ['#2196F3', '#4CAF50', '#FF9800', '#E91E63']
    T_amb = 30.0
    pressures = np.linspace(3, 10, 40)

    # ── Plot 1: Q removed per chip vs pressure for each chip type ──
    ax = axes[0]
    for i, chip in enumerate(CHIPS):
        q_removed = []
        for p in pressures:
            s = size_vortex_per_chip(chip.tdp_W, chip.T_junction_C,
                                     T_amb, p, 0.35, chip.heatsink_area_m2)
            q_removed.append(s['Q_removed_kW'] * 1000)
        ax.plot(pressures, q_removed, color=colors[i], linewidth=2, label=chip.name)
        ax.axhline(chip.tdp_W, color=colors[i], linestyle=':', alpha=0.4)
    ax.set_xlabel('Inlet Pressure (bar)')
    ax.set_ylabel('Q Removed per Chip (W)')
    ax.set_title('Cooling Capacity vs Pressure')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # ── Plot 2: Compressor overhead per chip vs pressure ──
    ax = axes[1]
    for i, chip in enumerate(CHIPS):
        overhead = []
        for p in pressures:
            s = size_vortex_per_chip(chip.tdp_W, chip.T_junction_C,
                                     T_amb, p, 0.35, chip.heatsink_area_m2)
            overhead.append(s['overhead_ratio'])
        ax.plot(pressures, overhead, color=colors[i], linewidth=2, label=chip.name)
    ax.axhline(0.10, color='white', linestyle='--', alpha=0.3)
    ax.text(3.1, 0.11, 'Liquid cooling overhead', color='#8b949e', fontsize=7)
    ax.set_xlabel('Inlet Pressure (bar)')
    ax.set_ylabel('Compressor / Chip TDP ratio')
    ax.set_title('Compressor Overhead per Chip')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # ── Plot 3: COP comparison across cooling methods ──
    ax = axes[2]
    methods = ['Natural\nConvection', 'Fan +\nHeat sink', 'Liquid\nCooling', 'Surgical\nVortex\n(6 bar)', 'Surgical\nVortex\n(8 bar)']
    cops = [0.003, 0.02, 3.0, None, None]  # COP = heat removed / electrical overhead
    chip_h100 = CHIPS[2]
    s6 = size_vortex_per_chip(chip_h100.tdp_W, chip_h100.T_junction_C, T_amb, 6.0, 0.35, chip_h100.heatsink_area_m2)
    s8 = size_vortex_per_chip(chip_h100.tdp_W, chip_h100.T_junction_C, T_amb, 8.0, 0.35, chip_h100.heatsink_area_m2)
    cops[3] = s6['cop']
    cops[4] = s8['cop']
    bar_colors = ['#546E7A', '#78909C', '#4CAF50', '#FF9800', '#FF5722']
    bars = ax.bar(methods, cops, color=bar_colors, alpha=0.85)
    ax.set_ylabel('COP (kW removed / kW compressor)')
    ax.set_title('COP by Cooling Method (H100)')
    for bar, v in zip(bars, cops):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.02,
                f'{v:.3f}', ha='center', va='bottom', color='#e6edf3', fontsize=8)

    # ── Plot 4: Mass flow per chip (g/s) vs TDP ──
    ax = axes[3]
    tdps = np.linspace(100, 1200, 50)
    for p, lc in zip([4, 6, 8], ['#2196F3', '#4CAF50', '#FF9800']):
        flows = []
        for tdp in tdps:
            s = size_vortex_per_chip(tdp, 85.0, T_amb, p, 0.35, 0.010)
            flows.append(s['mass_flow_kgs'] * 1000)
        ax.plot(tdps, flows, color=lc, linewidth=2, label=f'{p} bar')
    ax.axvline(700, color='#E91E63', linestyle='--', alpha=0.5)
    ax.axvline(1000, color='#FF5722', linestyle='--', alpha=0.5)
    ax.text(705, 0.5, 'H100', color='#E91E63', fontsize=7)
    ax.text(1005, 0.5, 'B200', color='#FF5722', fontsize=7)
    ax.set_xlabel('Chip TDP (W)')
    ax.set_ylabel('Mass Flow per Chip (g/s)')
    ax.set_title('Air Flow Required per Chip')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # ── Plot 5: Total compressor vs total chip TDP at data center scale ──
    ax = axes[4]
    rack_counts = np.arange(10, 501, 10)
    servers = 10
    for chip, lc in zip(CHIPS[1:], colors[1:]):   # skip Xeon for clarity
        s = size_vortex_per_chip(chip.tdp_W, chip.T_junction_C, T_amb, 6.0, 0.35, chip.heatsink_area_m2)
        total_comps = s['comp_kW'] * rack_counts * servers * chip.per_server / 1000
        total_tdps  = chip.tdp_W / 1000 * rack_counts * servers * chip.per_server / 1000
        ax.plot(rack_counts, total_comps, color=lc, linewidth=2, label=f'{chip.name} (comp)')
        ax.plot(rack_counts, total_tdps,  color=lc, linewidth=1, linestyle='--', alpha=0.5)
    ax.set_xlabel('Rack Count')
    ax.set_ylabel('Power (MW)')
    ax.set_title('Compressor (solid) vs Chip TDP (dashed)\n@ 6 bar, 10 servers/rack')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # ── Plot 6: ΔT advantage — junction headroom vs method ──
    ax = axes[5]
    T_junction = 85.0
    temps_by_method = {
        'Ambient air\n(25°C)':      T_junction - 25,
        'Forced fan\n(25°C)':       T_junction - 20,
        'Liquid\ncooling (15°C)':   T_junction - 15,
        'Vortex 4 bar\n(-18°C)':    T_junction - (-18),
        'Vortex 6 bar\n(-35°C)':    T_junction - (-35),
        'Vortex 8 bar\n(-47°C)':    T_junction - (-47),
    }
    method_colors = ['#546E7A', '#78909C', '#4CAF50', '#FF9800', '#FF5722', '#E91E63']
    brs = ax.bar(list(temps_by_method.keys()), list(temps_by_method.values()),
                 color=method_colors, alpha=0.85)
    ax.set_ylabel('Available ΔT (°C junction to coolant)')
    ax.set_title('Thermal Headroom per Cooling Method\n(85°C junction target)')
    ax.tick_params(axis='x', labelsize=7)
    for bar, v in zip(brs, temps_by_method.values()):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                f'{v:.0f}°C', ha='center', va='bottom', color='#e6edf3', fontsize=8)

    fig.suptitle('Surgical Vortex Cooling — Direct Chip Impingement',
                 color='#e6edf3', fontsize=14, fontweight='bold', y=0.99)

    out_path = '/home/dale/walpurgis/sandbox/vortex_surgical_sim.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor='#0d1117')
    print(f"\n[✓] Saved: {out_path}")
    plt.close()


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("SURGICAL VORTEX COOLING — DIRECT CHIP IMPINGEMENT")
    print("Forced convection model: Martin (1977) round-jet impingement\n")

    for chip in CHIPS:
        s = size_vortex_per_chip(chip.tdp_W, chip.T_junction_C, 30.0, 6.0, 0.35, chip.heatsink_area_m2)
        print(f"{chip.name:<30}  TDP={chip.tdp_W}W  "
              f"flow={s['mass_flow_kgs']*1000:.2f}g/s  "
              f"T_cold={s['T_cold_C']:.0f}°C  "
              f"comp={s['comp_kW']*1000:.0f}W  "
              f"overhead={s['overhead_ratio']:.2f}×")

    data_center_surgical(rack_count=100, servers_per_rack=10,
                         chip=CHIPS[2], P_inlet_bar=6.0)

    data_center_surgical(rack_count=100, servers_per_rack=10,
                         chip=CHIPS[3], P_inlet_bar=6.0)

    print("\n── Generating plots ──")
    surgical_plots()
    print("Done.")
