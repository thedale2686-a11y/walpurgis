#!/usr/bin/env python3
"""
Vortex-chilled dielectric oil pod — thermal model.
Architecture: compressor → vortex tube → cold air HX → oil loop → sealed die pod.
No water. No direct air impingement. Oil contacts die directly.
"""

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec

# ── Constants ─────────────────────────────────────────────────────────────────
GAMMA     = 1.4
CP_AIR    = 1005       # J/(kg·K)
R_AIR     = 287        # J/(kg·K)

# Dielectric mineral oil (Castrol Transaqua HT / Midel 7131 typical)
CP_OIL    = 1670       # J/(kg·K)
RHO_OIL   = 860        # kg/m³
K_OIL     = 0.17       # W/(m·K) — low but Pr is huge
MU_OIL_25 = 0.030      # Pa·s at 25°C (drops fast with temp)
PR_OIL_25 = 200        # Prandtl at 25°C (high → good convection)

# ── Vortex tube ───────────────────────────────────────────────────────────────

def vortex_tube(T_inlet_C=20.0, P_inlet_bar=6.0, cold_fraction=0.35,
                mass_flow_kgs=0.1, eta_s=0.72, eta_c=0.80):
    T_in = T_inlet_C + 273.15
    P1, P2 = P_inlet_bar * 1e5, 1.013e5
    pr = P1 / P2
    mu = np.clip(cold_fraction, 0.15, 0.70)
    dT_cold = (T_in - T_in * (1/pr)**((GAMMA-1)/GAMMA)) * (mu**0.206) * eta_s
    T_cold = T_in - dT_cold
    m_c = mass_flow_kgs * cold_fraction
    m_h = mass_flow_kgs * (1 - cold_fraction)
    T_hot_raw = (mass_flow_kgs * T_in - m_c * T_cold) / m_h
    T_hot = min(T_hot_raw, min(T_in * pr**((GAMMA-1)/GAMMA), T_in + 120 + 273.15))
    W_comp = mass_flow_kgs * R_AIR * T_in * np.log(pr) / eta_c
    return dict(
        T_cold_C = T_cold - 273.15,
        T_hot_C  = T_hot  - 273.15,
        m_cold   = m_c,
        m_hot    = m_h,
        comp_kW  = W_comp / 1000,
        cold_kW  = m_c * CP_AIR * dT_cold / 1000,
        hot_kW   = m_h * CP_AIR * (T_hot - T_in) / 1000,
    )


# ── Oil viscosity model (Walther equation approximation) ─────────────────────

def oil_viscosity(T_C):
    """Kinematic viscosity of mineral dielectric oil, m²/s. Drops sharply with temp."""
    # Empirical fit for Midel 7131 / similar synthetic ester
    T_K = T_C + 273.15
    log_log_nu = -3.55 + 1400 / T_K   # Walther approx
    nu = 10 ** (10 ** log_log_nu - 0.7) * 1e-6  # m²/s
    return np.clip(nu, 1e-7, 5e-4)


# ── Oil jet impingement on die (Martin 1977, modified for liquid) ─────────────

def oil_impingement_h(T_oil_C, flow_m3s_per_nozzle, nozzle_diam_m=0.003,
                      die_area_m2=0.0008):
    """
    Convection coefficient: oil jet on GPU die surface.
    High Prandtl number fluid → Nu scales as Pr^0.42 → massive h vs air.
    """
    nu = oil_viscosity(T_oil_C)
    rho = RHO_OIL
    Pr = CP_OIL * (nu * rho) / K_OIL

    A_nozzle = np.pi * (nozzle_diam_m / 2) ** 2
    v_jet = flow_m3s_per_nozzle / A_nozzle
    Re = v_jet * nozzle_diam_m / nu

    Nu = 0.5 * Re**0.5 * Pr**0.42
    h = Nu * K_OIL / nozzle_diam_m
    return h, Re, Pr


# ── Air-to-oil heat exchanger ─────────────────────────────────────────────────

def air_oil_hx(T_air_cold_C, m_air_kgs, T_oil_in_C, m_oil_kgs, effectiveness=0.75):
    """
    Counter-flow compact HX: vortex cold air chills oil.
    Returns chilled oil outlet temperature.
    """
    C_air = m_air_kgs * CP_AIR
    C_oil = m_oil_kgs * CP_OIL
    C_min = min(C_air, C_oil)
    C_max = max(C_air, C_oil)

    Q_max = C_min * (T_oil_in_C - T_air_cold_C)
    Q_actual = effectiveness * Q_max

    T_oil_out_C = T_oil_in_C - Q_actual / C_oil
    T_air_out_C = T_air_cold_C + Q_actual / C_air
    return T_oil_out_C, T_air_out_C, Q_actual / 1000  # kW


# ── Full system: vortex → HX → oil pod → die ─────────────────────────────────

def oil_pod_system(
    chip_tdp_W       = 700,
    T_junction_max   = 83.0,
    package_area_m2  = 0.0049,      # H100 SXM module: 70×70mm
    fin_enhancement  = 8.0,         # finned copper spreader in oil: 8× base area
    fin_efficiency   = 0.85,
    n_nozzles        = 6,
    nozzle_diam_m    = 0.003,
    T_ambient_C      = 30.0,
    P_inlet_bar      = 6.0,
    cold_fraction    = 0.35,
    hx_effectiveness = 0.75,
    safety_margin    = 1.25,
):
    """
    Iterates to find: minimum vortex mass flow to keep junction below T_junction_max.
    Contact area is finned copper spreader bonded to package surface in oil.
    Effective area = package_area × fin_enhancement × fin_efficiency.
    """
    effective_area = package_area_m2 * fin_enhancement * fin_efficiency

    # ΔT budget: junction → spreader → oil
    # Spreader resistance ~0.005 K/W (good TIM), then oil convection
    dT_spreader = chip_tdp_W * 0.005
    T_oil_pod_in  = T_junction_max - dT_spreader - 10
    T_oil_pod_out = T_oil_pod_in + 15
    m_oil = (chip_tdp_W * safety_margin) / (CP_OIL * 15)

    # Binary search on vortex mass flow
    lo, hi = 1e-4, 2.0
    for _ in range(50):
        mid = (lo + hi) / 2
        vt = vortex_tube(T_ambient_C, P_inlet_bar, cold_fraction, mid)
        T_oil_chilled, _, _ = air_oil_hx(
            vt['T_cold_C'], vt['m_cold'],
            T_oil_pod_out, m_oil, hx_effectiveness
        )
        if T_oil_chilled <= T_oil_pod_in:
            hi = mid
        else:
            lo = mid

    m_vortex = hi
    vt = vortex_tube(T_ambient_C, P_inlet_bar, cold_fraction, m_vortex)
    T_oil_chilled, T_air_warmed, Q_hx = air_oil_hx(
        vt['T_cold_C'], vt['m_cold'],
        T_oil_pod_out, m_oil, hx_effectiveness
    )

    # Actual junction temperature through full resistance chain
    flow_per_nozzle = m_oil / (RHO_OIL * n_nozzles)
    h_oil, Re, Pr = oil_impingement_h(T_oil_chilled, flow_per_nozzle,
                                       nozzle_diam_m, package_area_m2)
    T_junction = T_oil_chilled + (chip_tdp_W / (h_oil * effective_area)) + dT_spreader

    comp_kW = vt['comp_kW']
    overhead_ratio = comp_kW / (chip_tdp_W / 1000)

    return dict(
        m_vortex_gs   = m_vortex * 1000,
        T_cold_C      = vt['T_cold_C'],
        T_hot_C       = vt['T_hot_C'],
        T_oil_in_C    = T_oil_chilled,
        T_oil_out_C   = T_oil_pod_out,
        T_junction_C  = T_junction,
        h_oil         = h_oil,
        Re_oil        = Re,
        Pr_oil        = Pr,
        m_oil_gs      = m_oil * 1000,
        comp_kW       = comp_kW,
        hot_kW        = vt['hot_kW'],
        overhead_ratio= overhead_ratio,
        cop           = (chip_tdp_W / 1000) / comp_kW,
    )


# ── Print results ─────────────────────────────────────────────────────────────

def print_comparison(P_bar=6.0, T_amb=30.0):
    # (name, tdp_W, T_junction_max, package_area_m2)
    chips = [
        ('Intel Xeon',    250, 95,  0.004),   # LGA ~63×63mm
        ('AMD EPYC 9654', 360, 95,  0.005),   # SP5 ~75×60mm
        ('NVIDIA H100',   700, 83,  0.0049),  # SXM 70×70mm
        ('NVIDIA B200',  1000, 85,  0.006),   # SXM6 ~78×78mm
    ]

    print(f"\n{'='*70}")
    print(f"VORTEX-CHILLED OIL POD SYSTEM — {P_bar} bar, {T_amb}°C ambient")
    print(f"Architecture: vortex cold air → HX → oil loop → sealed die pod")
    print(f"{'='*70}")

    print(f"\n{'Chip':<20} {'T_junc':>7} {'h_oil':>7} {'comp_W':>8} "
          f"{'overhead':>9} {'COP':>6} {'oil_g/s':>8}")
    print('-'*70)

    for name, tdp, Tj, pkg_a in chips:
        r = oil_pod_system(tdp, Tj, pkg_a, P_inlet_bar=P_bar, T_ambient_C=T_amb)
        print(f"{name:<20} {r['T_junction_C']:>6.1f}°C {r['h_oil']:>6.0f} "
              f"W/m²K {r['comp_kW']*1000:>6.0f}W {r['overhead_ratio']:>7.2f}× "
              f"{r['cop']:>6.3f} {r['m_oil_gs']:>6.1f}g/s")

    print(f"\n── Comparison: direct air impingement vs oil pod (H100) ──")
    r_air = dict(T_junction_C=54.6, h=528,   comp_kW=4.652, overhead=6.65, cop=0.150)
    r_oil = oil_pod_system(700, 83, 0.0049, P_inlet_bar=P_bar)
    print(f"  Air impingement:  T_j={r_air['T_junction_C']:.1f}°C  "
          f"h=528 W/m²K  comp={r_air['comp_kW']*1000:.0f}W  overhead={r_air['overhead']:.2f}×")
    print(f"  Oil pod:          T_j={r_oil['T_junction_C']:.1f}°C  "
          f"h={r_oil['h_oil']:.0f} W/m²K  comp={r_oil['comp_kW']*1000:.0f}W  "
          f"overhead={r_oil['overhead_ratio']:.2f}×")
    print(f"\n  h improvement:     {r_oil['h_oil']/528:.1f}× better heat transfer")
    print(f"  compressor saving: {(1 - r_oil['comp_kW']/r_air['comp_kW'])*100:.0f}% less")
    print(f"  junction drop:     {r_air['T_junction_C'] - r_oil['T_junction_C']:.1f}°C cooler")

    print(f"\n── Data center scale (100 racks × 10 servers × 8 H100s = 8000 chips) ──")
    n = 8000
    r_h = oil_pod_system(700, 83, 0.0008, P_inlet_bar=P_bar)
    total_comp = r_h['comp_kW'] * n
    total_tdp  = 700 * n / 1000
    total_hot  = r_h['hot_kW'] * n
    liq_overhead = total_tdp * 0.10
    print(f"  Total chip TDP:    {total_tdp:.0f} kW")
    print(f"  Vortex compressor: {total_comp:.0f} kW  ({r_h['overhead_ratio']:.2f}× TDP)")
    print(f"  Liquid cooling:    {liq_overhead:.0f} kW  (0.10× TDP, PUE 1.1)")
    print(f"  Oil pod overhead:  {total_comp/liq_overhead:.1f}× liquid cooling")
    print(f"  Hot exhaust:       {total_hot:.0f} kW @ {r_h['T_hot_C']:.0f}°C (district heating)")
    print(f"  Water used:        0 litres")


# ── Plots ─────────────────────────────────────────────────────────────────────

def oil_pod_plots():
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
    pressures = np.linspace(3, 10, 40)
    T_amb = 30.0

    chips = [
        ('Intel Xeon',    250, 95,  0.004),
        ('AMD EPYC 9654', 360, 95,  0.005),
        ('NVIDIA H100',   700, 83,  0.0049),
        ('NVIDIA B200',  1000, 85,  0.006),
    ]

    # Plot 1: Junction temp vs pressure for each chip
    ax = axes[0]
    for i, (name, tdp, Tj, da) in enumerate(chips):
        T_juncs = [oil_pod_system(tdp, Tj, da, P_inlet_bar=p)['T_junction_C']
                   for p in pressures]
        ax.plot(pressures, T_juncs, color=colors[i], linewidth=2, label=name)
    ax.axhline(78, color='#FF5722', linestyle='--', alpha=0.5)
    ax.axhline(0,  color='white',   linestyle=':', alpha=0.2)
    ax.text(3.1, 79, 'H100 throttle start', color='#FF5722', fontsize=7)
    ax.set_xlabel('Inlet Pressure (bar)')
    ax.set_ylabel('Junction Temperature (°C)')
    ax.set_title('Die Junction Temp — Oil Pod\n(vortex cold → HX → oil → die)')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 2: Compressor overhead ratio vs pressure
    ax = axes[1]
    for i, (name, tdp, Tj, pkg_a) in enumerate(chips):
        overheads = [oil_pod_system(tdp, Tj, pkg_a, P_inlet_bar=p)['overhead_ratio']
                     for p in pressures]
        ax.plot(pressures, overheads, color=colors[i], linewidth=2, label=name)
    ax.axhline(0.10, color='white', linestyle='--', alpha=0.3)
    ax.text(3.1, 0.12, 'Liquid cooling overhead', color='#8b949e', fontsize=7)
    ax.set_xlabel('Inlet Pressure (bar)')
    ax.set_ylabel('Compressor / Chip TDP')
    ax.set_title('Overhead Ratio — Oil Pod vs Pressure')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 3: h_oil vs oil flow rate (shows what different pump speeds give you)
    ax = axes[2]
    flows = np.linspace(0.5, 20, 60)  # g/s
    for T_oil, lc, lbl in zip([-20, 0, 20, 40],
                               ['#E91E63','#FF9800','#4CAF50','#2196F3'],
                               ['-20°C', '0°C', '+20°C', '+40°C']):
        hs = []
        for f in flows:
            flow_m3s = (f / 1000) / RHO_OIL / 6  # per nozzle, 6 nozzles
            h, _, _ = oil_impingement_h(T_oil, flow_m3s)
            hs.append(h)
        ax.plot(flows, hs, color=lc, linewidth=2, label=f'Oil @ {lbl}')
    ax.axhline(528,  color='white', linestyle=':', alpha=0.4)
    ax.axhline(5000, color='#4CAF50', linestyle=':', alpha=0.4)
    ax.text(0.6, 580,  'Air impingement (h=528)', color='#8b949e', fontsize=7)
    ax.text(0.6, 5100, 'Water block (h=5000)',    color='#4CAF50', fontsize=7)
    ax.set_xlabel('Oil Flow Rate (g/s per chip)')
    ax.set_ylabel('h (W/m²·K)')
    ax.set_title('Oil Convection Coefficient vs Flow\n(6-nozzle jet impingement on die)')
    ax.legend(fontsize=7, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 4: Side-by-side cooling method comparison (H100)
    ax = axes[3]
    methods = ['Ambient\nAir', 'Forced\nFan', 'Liquid\nCooling\n(15°C)',
               'Vortex\nAir\nImpinge', 'Vortex\nOil Pod\n(6 bar)',
               'Vortex\nOil Pod\n(8 bar)']
    T_juncs_methods = [95, 88, 25.0, 54.6, None, None]
    r6 = oil_pod_system(700, 83, 0.0049, P_inlet_bar=6.0)
    r8 = oil_pod_system(700, 83, 0.0049, P_inlet_bar=8.0)
    T_juncs_methods[4] = r6['T_junction_C']
    T_juncs_methods[5] = r8['T_junction_C']
    bcolors = ['#546E7A','#78909C','#2196F3','#FF9800','#4CAF50','#E91E63']
    bars = ax.bar(methods, T_juncs_methods, color=bcolors, alpha=0.85)
    ax.axhline(78, color='#FF5722', linestyle='--', alpha=0.6)
    ax.axhline(0,  color='white',   linestyle=':', alpha=0.2)
    ax.text(0, 79, 'Throttle threshold', color='#FF5722', fontsize=7)
    for bar, v in zip(bars, T_juncs_methods):
        ax.text(bar.get_x() + bar.get_width()/2, max(v+1, 2),
                f'{v:.0f}°C', ha='center', va='bottom', color='#e6edf3', fontsize=8)
    ax.set_ylabel('Junction Temperature (°C)')
    ax.set_title('H100 Junction Temp by Cooling Method')
    ax.tick_params(axis='x', labelsize=7)

    # Plot 5: Total system power breakdown (8000 H100 data center)
    ax = axes[4]
    n_chips = 8000
    tdp_total = 700 * n_chips / 1e6  # MW
    categories = ['Chip TDP', 'Cooling\noverhead', 'Hot exhaust\nrecoverable']
    liquid_vals = [tdp_total, tdp_total * 0.10, tdp_total * 0.0]
    vortex_vals = [tdp_total, r6['comp_kW'] * n_chips / 1e6,
                   r6['hot_kW'] * n_chips / 1e6]
    x = np.arange(len(categories))
    w = 0.35
    ax.bar(x - w/2, liquid_vals, w, label='Liquid cooling', color='#2196F3', alpha=0.85)
    ax.bar(x + w/2, vortex_vals, w, label='Vortex oil pod', color='#FF9800', alpha=0.85)
    ax.set_xticks(x)
    ax.set_xticklabels(categories, fontsize=8)
    ax.set_ylabel('Power (MW)')
    ax.set_title('8000× H100 Data Center\nSystem Power Breakdown')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 6: The water elimination argument — gallons/day vs cooling method
    ax = axes[5]
    rack_counts = np.arange(50, 1001, 50)
    servers_per_rack = 10
    chips_per_server = 8
    tdp_per_chip_kW = 0.7

    # Evaporative tower: ~1.8L per kWh of heat rejected (industry estimate)
    # CDU with water-cooled condenser: ~0.5L per kWh
    # Air economizer (cold climate): 0 water
    # Vortex oil pod: 0 water
    hours_per_day = 24
    liters_per_kWh_tower = 1.8
    liters_per_kWh_cdu   = 0.5

    for method, rate, lc, lbl in [
        ('Cooling tower', liters_per_kWh_tower, '#F44336', 'Cooling tower'),
        ('CDU + condenser', liters_per_kWh_cdu, '#FF9800', 'CDU + condenser'),
    ]:
        water_L_day = []
        for racks in rack_counts:
            n = racks * servers_per_rack * chips_per_server
            heat_kWh_day = n * tdp_per_chip_kW * hours_per_day
            water_L_day.append(heat_kWh_day * rate)
        ax.plot(rack_counts, np.array(water_L_day) / 1000,
                color=lc, linewidth=2, label=lbl)

    ax.axhline(0, color='#4CAF50', linewidth=2.5, label='Vortex oil pod (0 water)')
    ax.set_xlabel('Rack Count')
    ax.set_ylabel('Water Consumption (kL/day)')
    ax.set_title('Daily Water Use — Cooling Methods\n(H100 cluster, 8 GPUs/server)')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    fig.suptitle('Vortex-Chilled Dielectric Oil Pod — System Analysis',
                 color='#e6edf3', fontsize=14, fontweight='bold', y=0.99)

    out = '/home/dale/walpurgis/sandbox/vortex_oil_pod_sim.png'
    plt.savefig(out, dpi=150, bbox_inches='tight', facecolor='#0d1117')
    print(f"\n[✓] Saved: {out}")
    plt.close()


if __name__ == '__main__':
    print_comparison(P_bar=6.0)
    print_comparison(P_bar=8.0)
    print("\n── Generating plots ──")
    oil_pod_plots()
    print("Done.")
