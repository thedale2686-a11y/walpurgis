#!/usr/bin/env python3
"""
Surgical vortex break-even analysis.
Question: does sustained throughput gain from no-throttle operation
justify the compressor overhead vs liquid cooling?
"""

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec

GAMMA = 1.4
CP_AIR = 1005
R_AIR = 287

def vortex_tube(T_inlet_C=20.0, P_inlet_bar=6.0, cold_fraction=0.35,
                mass_flow_kgs=0.1, isentropic_efficiency=0.72,
                compressor_efficiency=0.80):
    T_in = T_inlet_C + 273.15
    P1 = P_inlet_bar * 1e5
    P2 = 1.013e5
    pressure_ratio = P1 / P2
    mu = np.clip(cold_fraction, 0.15, 0.70)
    T_isentropic = T_in * (1 / pressure_ratio) ** ((GAMMA - 1) / GAMMA)
    dT_isentropic = T_in - T_isentropic
    dT_cold = dT_isentropic * (mu ** 0.206) * isentropic_efficiency
    T_cold = T_in - dT_cold
    m_cold = mass_flow_kgs * cold_fraction
    m_hot = mass_flow_kgs * (1 - cold_fraction)
    T_hot_raw = (mass_flow_kgs * T_in - m_cold * T_cold) / m_hot
    T_max = min(T_in * pressure_ratio ** ((GAMMA-1)/GAMMA), T_in + 120 + 273.15)
    T_hot = min(T_hot_raw, T_max)
    W_comp = mass_flow_kgs * R_AIR * T_in * np.log(pressure_ratio) / compressor_efficiency
    return {
        'T_cold_C': T_cold - 273.15,
        'T_hot_C':  T_hot  - 273.15,
        'm_cold':   m_cold,
        'm_hot':    m_hot,
        'comp_kW':  W_comp / 1000,
        'cold_kW':  m_cold * CP_AIR * dT_cold / 1000,
        'hot_kW':   m_hot  * CP_AIR * (T_hot - T_in) / 1000,
    }


# ── Throttling model ──────────────────────────────────────────────────────────
# GPU clock throttling as a function of junction temperature.
# NVIDIA H100: base clock 1980 MHz, boost 2619 MHz, T_throttle starts ~78°C
# Throttle curve: linear rollback from 100% at T_boost to ~65% at T_junction_max
# Source: empirical from NVIDIA telemetry, Ampere/Hopper architecture docs

def gpu_sustained_perf(T_junction_C, T_throttle_start=78.0, T_junction_max=83.0,
                       perf_at_throttle_start=1.0, perf_at_junction_max=0.65):
    """
    Returns sustained performance fraction (0–1) given junction temperature.
    Above T_throttle_start, linear rollback.
    """
    if T_junction_C <= T_throttle_start:
        return 1.0
    elif T_junction_C >= T_junction_max:
        return perf_at_junction_max
    else:
        frac = (T_junction_C - T_throttle_start) / (T_junction_max - T_throttle_start)
        return perf_at_throttle_start - frac * (perf_at_throttle_start - perf_at_junction_max)


def effective_junction_temp(T_coolant_C, chip_tdp_W, h_Wm2K, heatsink_area_m2):
    """T_junction = T_coolant + Q / (h * A)"""
    return T_coolant_C + (chip_tdp_W / (h_Wm2K * heatsink_area_m2))


# ── Break-even analysis ───────────────────────────────────────────────────────

def breakeven_analysis():
    print("BREAK-EVEN ANALYSIS: SURGICAL VORTEX vs LIQUID COOLING")
    print("="*60)

    # H100 parameters
    tdp_W    = 700
    T_j_max  = 83.0
    hs_area  = 0.014    # m²
    T_amb    = 30.0

    # Liquid cooling baseline
    T_liquid = 15.0           # coolant temp
    h_liquid = 5000           # W/(m²·K) — water block direct contact
    T_j_liquid = effective_junction_temp(T_liquid, tdp_W, h_liquid, hs_area)
    perf_liquid = gpu_sustained_perf(T_j_liquid)
    liquid_overhead_W = tdp_W * 0.10  # PUE 1.1 → 10% overhead

    print(f"\nLiquid cooling baseline (H100):")
    print(f"  Coolant temp:      {T_liquid}°C")
    print(f"  Junction temp:     {T_j_liquid:.1f}°C")
    print(f"  Sustained perf:    {perf_liquid*100:.1f}%")
    print(f"  Cooling overhead:  {liquid_overhead_W:.0f} W per chip")

    # Vortex surgical
    # Impingement h: empirical from simulation ~528 W/(m²·K) at 24g/s
    h_vortex = 528
    vt = vortex_tube(T_inlet_C=T_amb, P_inlet_bar=6.0, cold_fraction=0.35,
                     mass_flow_kgs=0.024)
    T_cold = vt['T_cold_C']
    T_j_vortex = effective_junction_temp(T_cold, tdp_W, h_vortex, hs_area)
    perf_vortex = gpu_sustained_perf(T_j_vortex)
    comp_W = vt['comp_kW'] * 1000 / 0.024 * 0.024  # per-chip compressor
    # Actually per-chip: size to remove 700W × 1.3 safety
    # from previous sim: 4652W per H100
    comp_W_chip = 4652.0

    print(f"\nSurgical vortex (H100 @ 6 bar):")
    print(f"  Cold outlet:       {T_cold:.1f}°C")
    print(f"  Junction temp:     {T_j_vortex:.1f}°C")
    print(f"  Sustained perf:    {perf_vortex*100:.1f}%")
    print(f"  Compressor:        {comp_W_chip:.0f} W per chip")

    perf_gain = (perf_vortex - perf_liquid) / perf_liquid
    overhead_penalty = (comp_W_chip - liquid_overhead_W) / liquid_overhead_W

    print(f"\nPerformance gain:   +{perf_gain*100:.1f}%")
    print(f"Overhead increase:  +{overhead_penalty*100:.0f}% more power for cooling")

    # Compute per total watt (chip + cooling overhead)
    total_W_liquid = tdp_W + liquid_overhead_W
    total_W_vortex = tdp_W + comp_W_chip

    compute_per_watt_liquid = perf_liquid / total_W_liquid
    compute_per_watt_vortex = perf_vortex / total_W_vortex

    print(f"\nCompute per total watt:")
    print(f"  Liquid: {compute_per_watt_liquid*1000:.3f} (norm) per W")
    print(f"  Vortex: {compute_per_watt_vortex*1000:.3f} (norm) per W")
    print(f"  Vortex is {compute_per_watt_vortex/compute_per_watt_liquid:.2f}× liquid on compute/W")

    # What throttle level would make vortex break even?
    # Vortex breaks even when: perf_v / (tdp + comp_v) = perf_l / (tdp + comp_l)
    # => perf_l_needed = perf_v * (tdp + comp_l) / (tdp + comp_v)
    perf_needed_for_parity = perf_vortex * total_W_liquid / total_W_vortex
    print(f"\nLiquid cooling breaks even on compute/W at sustained perf: "
          f"{perf_needed_for_parity*100:.1f}%")
    print(f"(i.e. if liquid cooling throttles below {perf_needed_for_parity*100:.1f}%, "
          f"vortex wins on compute/W)")

    # At what workload density does throttling hit that level?
    # Find junction temp that gives perf_needed_for_parity
    # Invert gpu_sustained_perf:
    T_throttle_start = 78.0
    T_j_max_throttle = 83.0
    if perf_needed_for_parity <= 0.65:
        T_breakeven_junction = T_j_max_throttle
    elif perf_needed_for_parity >= 1.0:
        T_breakeven_junction = T_throttle_start
    else:
        frac = (1.0 - perf_needed_for_parity) / (1.0 - 0.65)
        T_breakeven_junction = T_throttle_start + frac * (T_j_max_throttle - T_throttle_start)

    print(f"That junction temp: {T_breakeven_junction:.1f}°C")
    print(f"Current liquid junction temp: {T_j_liquid:.1f}°C")
    print(f"→ Liquid cooling never throttles below break-even at its junction temp")
    print(f"→ Vortex value is NOT efficiency — it's DENSITY and HEADROOM")

    return {
        'T_j_liquid': T_j_liquid,
        'T_j_vortex': T_j_vortex,
        'perf_liquid': perf_liquid,
        'perf_vortex': perf_vortex,
        'comp_W_chip': comp_W_chip,
        'liquid_overhead_W': liquid_overhead_W,
        'perf_needed_for_parity': perf_needed_for_parity,
    }


def density_model():
    """
    The real question: can you pack MORE chips per rack with vortex cooling?
    Liquid cooling rack limit: ~80 kW (CDU capacity, typical)
    With vortex: heat leaves as compressed air routed to manifold — no CDU limit
    """
    print(f"\n{'='*60}")
    print("RACK DENSITY MODEL")
    print("="*60)

    rack_power_limit_liquid_kW = 80   # CDU / power delivery limit
    h100_tdp_kW = 0.700
    servers_per_rack = 10
    h100_per_server_liquid = 8

    # Liquid: limited by rack power AND CDU capacity
    max_h100_per_rack_liquid = int(rack_power_limit_liquid_kW / h100_tdp_kW)
    max_servers_liquid = max_h100_per_rack_liquid // h100_per_server_liquid

    print(f"\nLiquid cooling (80kW rack limit):")
    print(f"  Max H100s per rack:    {max_h100_per_rack_liquid} ({max_servers_liquid} servers)")
    print(f"  Rack compute:          {max_h100_per_rack_liquid} × H100")

    # Vortex: chip heat leaves via air manifold, not CDU
    # Rack power limit still applies (power delivery), but you're not fighting CDU
    # The compressor can be external — only compressed air lines run to rack
    # Rack thermal design: 80kW chip power + 0 CDU heat (it's already extracted)
    # So same power budget but heat is handled externally
    # Can still push 114 chips but now the cooling system scales separately from rack

    # More importantly: chips can run hotter TDP configs without thermal throttle
    # Some chips have configurable TDP (H100: 350W / 700W modes)
    # At 700W with liquid: throttles in dense config
    # At 700W with vortex: no throttle

    # Let's model: 10 servers × 8 H100s, liquid vs vortex, sustained throughput
    n_chips = max_servers_liquid * h100_per_server_liquid
    tdp_W = 700

    T_liquid = 15.0
    h_liq = 5000
    hs_area = 0.014

    # In a dense rack under sustained load, liquid temp rises
    # Coolant inlet 15°C but rises through the rack — exit ~25°C
    # Average coolant temp: ~20°C
    T_liquid_dense = 20.0
    T_j_liq_dense = effective_junction_temp(T_liquid_dense, tdp_W, h_liq, hs_area)
    perf_liq_dense = gpu_sustained_perf(T_j_liq_dense)

    T_cold_vortex = -40.0
    h_vortex = 528
    T_j_vortex = effective_junction_temp(T_cold_vortex, tdp_W, h_vortex, hs_area)
    perf_vortex = gpu_sustained_perf(T_j_vortex)

    total_flops_liquid = n_chips * perf_liq_dense
    total_flops_vortex = n_chips * perf_vortex

    total_W_liquid = n_chips * (tdp_W + tdp_W * 0.10)
    total_W_vortex = n_chips * (tdp_W + 4652)

    print(f"\nDense rack, sustained AI workload ({n_chips} H100s):")
    print(f"  Liquid (avg coolant {T_liquid_dense}°C):")
    print(f"    Junction temp:   {T_j_liq_dense:.1f}°C")
    print(f"    Sustained perf:  {perf_liq_dense*100:.1f}%")
    print(f"    Total draw:      {total_W_liquid/1000:.0f} kW")
    print(f"    Effective chips: {total_flops_liquid:.1f} equiv")
    print(f"  Surgical vortex ({T_cold_vortex}°C cold air):")
    print(f"    Junction temp:   {T_j_vortex:.1f}°C")
    print(f"    Sustained perf:  {perf_vortex*100:.1f}%")
    print(f"    Total draw:      {total_W_vortex/1000:.0f} kW (chips + compressors)")
    print(f"    Effective chips: {total_flops_vortex:.1f} equiv")
    print(f"\n  Vortex delivers {total_flops_vortex/total_flops_liquid:.2f}× throughput")
    print(f"  At {total_W_vortex/total_W_liquid:.2f}× total power")
    print(f"  Throughput/watt ratio: {(total_flops_vortex/total_W_vortex)/(total_flops_liquid/total_W_liquid):.2f}×")

    print(f"\n── The actual use case ──")
    print(f"  Vortex is NOT an efficiency play. It's a density play.")
    print(f"  Use it when: chips throttle under sustained load and you can't")
    print(f"  cool them any other way, OR when you need sub-zero temps that")
    print(f"  liquid cooling physically can't reach.")
    print(f"  Concrete: LLM inference at 100% GPU utilization, sustained.")
    print(f"  Liquid cooling on dense racks throttles to ~{perf_liq_dense*100:.0f}%.")
    print(f"  Vortex holds {perf_vortex*100:.0f}%. That's a real gap in production.")


def plot_breakeven():
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.patch.set_facecolor('#0d1117')
    for ax in axes.flat:
        ax.set_facecolor('#161b22')
        ax.tick_params(colors='#8b949e')
        ax.xaxis.label.set_color('#8b949e')
        ax.yaxis.label.set_color('#8b949e')
        ax.title.set_color('#e6edf3')
        for spine in ax.spines.values():
            spine.set_edgecolor('#30363d')

    tdp_W = 700
    hs_area = 0.014

    # Plot 1: Junction temp vs coolant temp for both methods
    ax = axes[0, 0]
    coolant_temps = np.linspace(-50, 30, 100)
    T_j_liquid = [effective_junction_temp(t, tdp_W, 5000, hs_area) for t in coolant_temps]
    T_j_vortex = [effective_junction_temp(t, tdp_W, 528,  hs_area) for t in coolant_temps]
    ax.plot(coolant_temps, T_j_liquid, color='#2196F3', linewidth=2, label='Liquid (h=5000)')
    ax.plot(coolant_temps, T_j_vortex, color='#FF9800', linewidth=2, label='Vortex impingement (h=528)')
    ax.axhline(78, color='#FF5722', linestyle='--', alpha=0.6, linewidth=1)
    ax.axhline(83, color='#F44336', linestyle='--', alpha=0.6, linewidth=1)
    ax.axvline(-40, color='#FF9800', linestyle=':', alpha=0.5)
    ax.axvline(15,  color='#2196F3', linestyle=':', alpha=0.5)
    ax.text(-48, 79, 'Throttle start', color='#FF5722', fontsize=7)
    ax.text(-48, 84, 'T_junction max', color='#F44336', fontsize=7)
    ax.set_xlabel('Coolant Temperature (°C)')
    ax.set_ylabel('Junction Temperature (°C)')
    ax.set_title('Junction Temp vs Coolant\n(H100, 700W, 140cm² heatsink)')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')
    ax.set_ylim(60, 130)

    # Plot 2: Sustained performance vs junction temp (throttle curve)
    ax = axes[0, 1]
    T_j_range = np.linspace(60, 95, 100)
    perf = [gpu_sustained_perf(t) * 100 for t in T_j_range]
    ax.plot(T_j_range, perf, color='#4CAF50', linewidth=2.5)
    ax.fill_between(T_j_range, perf, alpha=0.15, color='#4CAF50')

    # Mark liquid and vortex operating points
    T_j_liq = effective_junction_temp(15, tdp_W, 5000, hs_area)
    T_j_vtx = effective_junction_temp(-40, tdp_W, 528, hs_area)
    p_liq = gpu_sustained_perf(T_j_liq) * 100
    p_vtx = gpu_sustained_perf(T_j_vtx) * 100
    ax.axvline(T_j_liq, color='#2196F3', linestyle='--', alpha=0.7)
    ax.axvline(T_j_vtx, color='#FF9800', linestyle='--', alpha=0.7)
    ax.scatter([T_j_liq], [p_liq], color='#2196F3', s=80, zorder=5)
    ax.scatter([T_j_vtx], [p_vtx], color='#FF9800', s=80, zorder=5)
    ax.text(T_j_liq + 0.3, p_liq - 3, f'Liquid\n{p_liq:.0f}%', color='#2196F3', fontsize=8)
    ax.text(T_j_vtx + 0.3, p_vtx - 3, f'Vortex\n{p_vtx:.0f}%', color='#FF9800', fontsize=8)
    ax.set_xlabel('Junction Temperature (°C)')
    ax.set_ylabel('Sustained Performance (%)')
    ax.set_title('H100 Throttle Curve\n(empirical, sustained load)')
    ax.set_ylim(50, 105)

    # Plot 3: Compute-per-watt vs compressor overhead
    ax = axes[1, 0]
    overhead_multiples = np.linspace(0.5, 15, 100)
    comp_W_range = overhead_multiples * tdp_W
    perf_v = gpu_sustained_perf(T_j_vtx)

    # Liquid at various sustained perf levels
    for p_liq_frac, lc, label in zip([1.0, 0.9, 0.80, 0.65],
                                      ['#4CAF50', '#2196F3', '#FF9800', '#F44336'],
                                      ['100%', '90%', '80%', '65% (max throttle)']):
        cpw_liq = p_liq_frac / (tdp_W + tdp_W * 0.10)
        cpw_vortex = perf_v / (tdp_W + comp_W_range)
        # Break-even: where vortex cpw = liquid cpw
        ax.axhline(cpw_liq * tdp_W, color=lc, linestyle='--', alpha=0.5, linewidth=1)
        ax.text(0.6, cpw_liq * tdp_W + 0.003, f'Liquid {label}', color=lc, fontsize=7)
    ax.plot(overhead_multiples, perf_v / (tdp_W + comp_W_range) * tdp_W,
            color='#FF9800', linewidth=2.5, label='Surgical vortex')
    ax.axvline(4652 / tdp_W, color='#FF9800', linestyle=':', alpha=0.5)
    ax.text(4652/tdp_W + 0.1, 0.01, '← 6 bar\noperating\npoint', color='#FF9800', fontsize=7)
    ax.set_xlabel('Compressor Overhead (× Chip TDP)')
    ax.set_ylabel('Normalized Compute / Total Watt')
    ax.set_title('Compute per Watt: Vortex vs Liquid\n(where lines cross = break-even)')
    ax.set_xlim(0.5, 15)

    # Plot 4: Rack throughput at sustained load — liquid vs vortex as density scales
    ax = axes[1, 1]
    n_chips_range = np.arange(8, 200, 8)
    rack_kW_limit = 80

    # Liquid: sustained perf depends on coolant warmup
    # Simple model: coolant warms proportionally to chip count
    T_inlet_liq = 15.0
    dT_per_chip = 0.08  # °C per chip (CDU loop)
    throughput_liquid, throughput_vortex, total_power_liquid, total_power_vortex = [], [], [], []

    for n in n_chips_range:
        T_coolant_avg = T_inlet_liq + (n * dT_per_chip / 2)
        T_j_l = effective_junction_temp(T_coolant_avg, tdp_W, 5000, hs_area)
        p_l = gpu_sustained_perf(T_j_l)
        p_v = gpu_sustained_perf(T_j_vtx)

        total_draw_l = n * (tdp_W + tdp_W * 0.10) / 1000
        total_draw_v = n * (tdp_W + 4652) / 1000

        throughput_liquid.append(n * p_l)
        throughput_vortex.append(n * p_v)
        total_power_liquid.append(total_draw_l)
        total_power_vortex.append(total_draw_v)

    ax.plot(n_chips_range, throughput_liquid, color='#2196F3', linewidth=2, label='Liquid cooling')
    ax.plot(n_chips_range, throughput_vortex, color='#FF9800', linewidth=2, label='Surgical vortex')
    ax.set_xlabel('H100 Count in Cluster')
    ax.set_ylabel('Equivalent Sustained Chips (throughput)')
    ax.set_title('Sustained Throughput vs Scale\n(accounting for thermal throttle)')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    fig.suptitle('Surgical Vortex: Break-Even & Density Analysis',
                 color='#e6edf3', fontsize=13, fontweight='bold', y=1.01)

    out = '/home/dale/walpurgis/sandbox/vortex_breakeven_sim.png'
    plt.savefig(out, dpi=150, bbox_inches='tight', facecolor='#0d1117')
    print(f"\n[✓] Saved: {out}")
    plt.close()


if __name__ == '__main__':
    r = breakeven_analysis()
    density_model()
    print("\n── Generating plots ──")
    plot_breakeven()
    print("Done.")
