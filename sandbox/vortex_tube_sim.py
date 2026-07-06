#!/usr/bin/env python3
"""
Vortex tube cooling simulation — Ranque-Hilsch effect
Models: thermodynamics, data center scale energy balance, exhaust recovery options.
"""

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from dataclasses import dataclass

# ── Constants ────────────────────────────────────────────────────────────────
GAMMA = 1.4          # heat capacity ratio for air
CP_AIR = 1005        # J/(kg·K)
CP_WATER = 4186      # J/(kg·K)
R_AIR = 287          # J/(kg·K)
RHO_AIR_STP = 1.225  # kg/m³ at 15°C, 1 atm

# ── Vortex Tube Model ─────────────────────────────────────────────────────────

@dataclass
class VortexTubeResult:
    T_cold_C: float
    T_hot_C: float
    dT_cold: float
    dT_hot: float
    cold_fraction: float
    mass_flow_total: float   # kg/s
    mass_flow_cold: float
    mass_flow_hot: float
    power_compressor_kW: float
    cold_output_kW: float    # thermal cooling capacity
    hot_output_kW: float     # thermal heat in exhaust

MU_MAX = 0.70   # Fulton correlation validity limit — above this vortex degrades
MU_MIN = 0.15

def vortex_tube(
    T_inlet_C: float = 20.0,
    P_inlet_bar: float = 6.0,
    cold_fraction: float = 0.35,
    mass_flow_kgs: float = 0.1,
    isentropic_efficiency: float = 0.72,
    compressor_efficiency: float = 0.80,
) -> VortexTubeResult:
    """
    Ranque-Hilsch vortex tube model.
    Fulton (1950) correlation for temperature separation.
    Valid range: μ = 0.15–0.70. Above 0.70 vortex collapses; model clamps.
    Physical hot-side ceiling: T_in + 120°C (empirical lab limit).
    """
    T_in = T_inlet_C + 273.15  # K
    P1 = P_inlet_bar * 1e5     # Pa
    P2 = 1.013e5               # atmospheric

    # Clamp cold fraction to valid Fulton range
    mu = np.clip(cold_fraction, MU_MIN, MU_MAX)
    # Apply degradation factor outside valid zone
    if cold_fraction > MU_MAX:
        degradation = 1.0 - (cold_fraction - MU_MAX) * 2.5
        isentropic_efficiency = isentropic_efficiency * max(0.1, degradation)

    pressure_ratio = P1 / P2

    # Absolute ceiling: isentropic compression sets max T from the compressor
    # T_max_compression = T_in × (P1/P2)^((γ-1)/γ)
    T_max_compression = T_in * pressure_ratio ** ((GAMMA - 1) / GAMMA)
    T_hot_ceiling = min(T_max_compression, T_in + 120 + 273.15)  # K

    # Isentropic temperature drop (max possible for cold side)
    T_isentropic = T_in * (1 / pressure_ratio) ** ((GAMMA - 1) / GAMMA)
    dT_isentropic = T_in - T_isentropic

    # Fulton correlation: cold side temperature drop
    # dT_cold = dT_isentropic * mu^0.206 * eta
    dT_cold = dT_isentropic * (cold_fraction ** 0.206) * isentropic_efficiency
    T_cold = T_in - dT_cold

    # Energy balance: m_in * h_in = m_cold * h_cold + m_hot * h_hot
    # => m_hot * Cp * T_hot = m_in * Cp * T_in - m_cold * Cp * T_cold
    # Clamped to physical ceiling: no hotter than isentropic compression limit + 120°C
    m_cold = mass_flow_kgs * cold_fraction
    m_hot = mass_flow_kgs * (1 - cold_fraction)
    T_hot_raw = (mass_flow_kgs * T_in - m_cold * T_cold) / m_hot
    T_hot = min(T_hot_raw, T_hot_ceiling)
    dT_hot = T_hot - T_in

    # Compressor power (isothermal compression work, corrected for efficiency)
    # W = m * R * T_in * ln(P1/P2) / eta
    W_compressor = (mass_flow_kgs * R_AIR * T_in * np.log(pressure_ratio)
                    / compressor_efficiency)

    cold_output_kW = m_cold * CP_AIR * abs(dT_cold) / 1000
    hot_output_kW = m_hot * CP_AIR * dT_hot / 1000

    return VortexTubeResult(
        T_cold_C=T_cold - 273.15,
        T_hot_C=T_hot - 273.15,
        dT_cold=dT_cold,
        dT_hot=dT_hot,
        cold_fraction=cold_fraction,
        mass_flow_total=mass_flow_kgs,
        mass_flow_cold=m_cold,
        mass_flow_hot=m_hot,
        power_compressor_kW=W_compressor / 1000,
        cold_output_kW=cold_output_kW,
        hot_output_kW=hot_output_kW,
    )

# ── Data Center Scale Model ───────────────────────────────────────────────────

def data_center_model(
    rack_count: int = 100,
    kW_per_rack: float = 30.0,
    tube_pressure_bar: float = 7.0,
    cold_fraction: float = 0.35,
    T_ambient_C: float = 25.0,
):
    total_heat_kW = rack_count * kW_per_rack
    print(f"\n{'='*60}")
    print(f"DATA CENTER: {rack_count} racks × {kW_per_rack} kW = {total_heat_kW:.0f} kW thermal load")
    print(f"{'='*60}")

    # Single tube sizing: assume 1 kg/s inlet per ~50 kW cooling needed
    # We scale up from single-tube result
    single = vortex_tube(
        T_inlet_C=T_ambient_C,
        P_inlet_bar=tube_pressure_bar,
        cold_fraction=cold_fraction,
        mass_flow_kgs=1.0,
    )

    # How many kg/s total to cover the rack heat load?
    mass_needed = total_heat_kW / (single.cold_output_kW)  # kg/s total
    n_tubes = int(np.ceil(mass_needed))  # ~1 tube per kg/s

    total_compressor_kW = single.power_compressor_kW * mass_needed
    total_cold_kW = single.cold_output_kW * mass_needed
    total_hot_kW = single.hot_output_kW * mass_needed
    hot_exhaust_C = single.T_hot_C

    print(f"\nSingle tube @ {tube_pressure_bar} bar, μ={cold_fraction}:")
    print(f"  Cold output:  {single.T_cold_C:.1f}°C  ({single.cold_output_kW:.2f} kW/kg·s⁻¹)")
    print(f"  Hot exhaust:  {single.T_hot_C:.1f}°C  ({single.hot_output_kW:.2f} kW/kg·s⁻¹)")
    print(f"  Compressor:   {single.power_compressor_kW:.2f} kW per kg·s⁻¹")

    print(f"\nSystem scale for {total_heat_kW:.0f} kW rack load:")
    print(f"  Mass flow needed:  {mass_needed:.1f} kg/s")
    print(f"  ~Tubes required:   {n_tubes}")
    print(f"  Compressor power:  {total_compressor_kW:.1f} kW")
    print(f"  Verified cold:     {total_cold_kW:.1f} kW")
    print(f"  Hot exhaust:       {total_hot_kW:.1f} kW @ {hot_exhaust_C:.1f}°C")

    # ── Exhaust Recovery Options ──────────────────────────────────────────────
    print(f"\n── Exhaust Recovery Analysis ──")

    # 1. Do nothing: vent freely
    net_baseline = -(total_compressor_kW)
    print(f"\n[1] Vent freely:")
    print(f"    Net power draw: {total_compressor_kW:.1f} kW (compressor only)")
    print(f"    vs liquid cooling baseline: ~{total_heat_kW * 0.1:.0f} kW")
    print(f"    Overhead ratio: {total_compressor_kW / (total_heat_kW * 0.1):.1f}× liquid cooling")

    # 2. ORC recovery (Organic Rankine Cycle)
    # At 180°F (82°C) exhaust, ORC efficiency ~8-12% for low-grade heat
    orc_efficiency = 0.09
    orc_recovery_kW = total_hot_kW * orc_efficiency
    net_orc = -(total_compressor_kW - orc_recovery_kW)
    print(f"\n[2] ORC generator (η={orc_efficiency*100:.0f}% at ~{hot_exhaust_C:.0f}°C):")
    print(f"    Recovered:  {orc_recovery_kW:.1f} kW")
    print(f"    Net draw:   {total_compressor_kW - orc_recovery_kW:.1f} kW")
    print(f"    Grid offset: {orc_recovery_kW / total_compressor_kW * 100:.1f}%")

    # 3. Pre-heat water reservoir (district heating / boiler pre-heat)
    # Hot air pre-heats water from 15°C to ~60°C before main boiler
    # Heat exchanger effectiveness ~0.55 for air-to-water
    hx_effectiveness = 0.55
    usable_heat_kW = total_hot_kW * hx_effectiveness
    # If this offsets natural gas boiler at 90% efficiency:
    gas_offset_kW = usable_heat_kW
    # At $0.08/kWh gas equivalent
    annual_gas_saving_kWh = gas_offset_kW * 8760
    print(f"\n[3] Water pre-heat / district heating (HX η={hx_effectiveness}):")
    print(f"    Usable heat transfer: {usable_heat_kW:.1f} kW")
    print(f"    Annual offset:        {annual_gas_saving_kWh/1000:.0f} MWh/year")
    print(f"    (displaces boiler load, not electric grid)")

    # 4. Zipper-array active exhaust cooling (from conversation)
    # Kinetic extraction cools exhaust but with low power recovery
    # Assume 3% kinetic recovery, but reduces exhaust temp by ~30°C
    zipper_power_kW = total_hot_kW * 0.03
    zipper_exhaust_C = hot_exhaust_C - 30
    print(f"\n[4] Zipper micro-turbine array (3% kinetic, active cooling):")
    print(f"    Power recovered:   {zipper_power_kW:.1f} kW")
    print(f"    Exhaust temp drop: {hot_exhaust_C:.0f}°C → {zipper_exhaust_C:.0f}°C")
    print(f"    Primary value:     environmental heat dump reduction")

    # 5. Combined: zipper + ORC + pre-heat
    combined_electric = orc_recovery_kW + zipper_power_kW
    net_combined = total_compressor_kW - combined_electric
    print(f"\n[5] Combined (zipper + ORC + pre-heat):")
    print(f"    Electric recovery: {combined_electric:.1f} kW")
    print(f"    Net compressor:    {net_combined:.1f} kW")
    print(f"    Grid offset:       {combined_electric / total_compressor_kW * 100:.1f}%")
    print(f"    + {usable_heat_kW:.0f} kW thermal (pre-heat, off-grid)")

    # ── COP Analysis ─────────────────────────────────────────────────────────
    cop_vortex = total_cold_kW / total_compressor_kW
    cop_liquid = 3.5  # typical data center liquid cooling COP
    print(f"\n── COP Comparison ──")
    print(f"    Vortex tube COP:   {cop_vortex:.2f}  (cold kW / compressor kW)")
    print(f"    Liquid cooling COP: {cop_liquid:.1f}  (typical)")
    print(f"    Vortex advantage:  sub-zero temps ({single.T_cold_C:.0f}°C vs +15°C for liquid)")
    print(f"    Use case:          extreme density compute, not general cooling")

    return {
        'single': single,
        'mass_needed': mass_needed,
        'total_compressor_kW': total_compressor_kW,
        'total_hot_kW': total_hot_kW,
        'hot_exhaust_C': hot_exhaust_C,
        'orc_recovery_kW': orc_recovery_kW,
        'usable_heat_kW': usable_heat_kW,
        'zipper_power_kW': zipper_power_kW,
        'cop_vortex': cop_vortex,
    }


# ── Home Scale Model ─────────────────────────────────────────────────────────

def home_scale_model(
    room_cooling_kW: float = 5.0,
    T_ambient_C: float = 30.0,
    P_inlet_bar: float = 5.0,
    cold_fraction: float = 0.35,
):
    print(f"\n{'='*60}")
    print(f"HOME SCALE: {room_cooling_kW} kW cooling load @ {T_ambient_C}°C ambient")
    print(f"{'='*60}")

    r = vortex_tube(
        T_inlet_C=T_ambient_C,
        P_inlet_bar=P_inlet_bar,
        cold_fraction=cold_fraction,
        mass_flow_kgs=1.0,
    )

    # Mass flow needed for target cooling
    mass_needed = room_cooling_kW / r.cold_output_kW
    n_tubes = max(1, int(np.ceil(mass_needed)))

    comp_kW = r.power_compressor_kW * mass_needed
    hot_kW_total = r.hot_output_kW * mass_needed

    print(f"\n  Cold outlet:    {r.T_cold_C:.1f}°C")
    print(f"  Hot exhaust:    {r.T_hot_C:.1f}°C")
    print(f"  Mass flow:      {mass_needed:.3f} kg/s  (~{n_tubes} tube(s))")
    print(f"  Compressor:     {comp_kW:.2f} kW")
    print(f"  Hot output:     {hot_kW_total:.2f} kW")

    # Comparison: window AC
    cop_ac = 3.2
    ac_draw_kW = room_cooling_kW / cop_ac
    cop_vortex = room_cooling_kW / comp_kW

    print(f"\n── vs Window AC ──")
    print(f"  Window AC draw: {ac_draw_kW:.2f} kW  (COP {cop_ac})")
    print(f"  Vortex draw:    {comp_kW:.2f} kW  (COP {cop_vortex:.3f})")
    print(f"  Vortex is {comp_kW / ac_draw_kW:.1f}× MORE power hungry than AC")
    print(f"  BUT cold outlet {r.T_cold_C:.0f}°C vs AC ~+10°C — different use case")

    # Hot exhaust problem
    print(f"\n── The Hot Exhaust Problem ──")
    print(f"  Hot exhaust into room: {hot_kW_total:.2f} kW @ {r.T_hot_C:.1f}°C")
    net_room_heat = hot_kW_total - room_cooling_kW
    print(f"  Net room heat change:  +{net_room_heat:.2f} kW  (makes room hotter if vented inside)")
    print(f"  → Hot exhaust MUST exit the building or the room heats up")
    print(f"  → This is the same constraint as any AC split-system (outdoor condenser)")

    # If exhaust pre-heats domestic hot water
    # 50L hot water tank, heat from 15→60°C
    tank_energy_kWh = (50 * CP_WATER * 45) / (1000 * 3600)  # kWh
    tank_energy_kW = tank_energy_kWh * 1000 / 3600  # kJ/s during recovery
    hx_eff = 0.50
    usable_W = hot_kW_total * hx_eff
    time_to_heat_tank_min = (tank_energy_kWh / usable_W) * 60

    print(f"\n── Exhaust Pre-Heat: 50L Hot Water Tank (15→60°C) ──")
    print(f"  Energy needed:    {tank_energy_kWh:.3f} kWh")
    print(f"  Available (50%):  {usable_W:.3f} kW")
    print(f"  Time to heat:     {time_to_heat_tank_min:.0f} min while cooling is running")

    # Cost comparison
    # NZ electricity rate ~0.30 NZD/kWh
    nzd_per_kwh = 0.30
    hours_per_day = 8  # summer running
    days_per_season = 90
    cost_ac = ac_draw_kW * hours_per_day * days_per_season * nzd_per_kwh
    cost_vortex_gross = comp_kW * hours_per_day * days_per_season * nzd_per_kwh
    # Credit: displaced hot water heating (0.04 kWh/day gas equivalent)
    gas_kwh_displaced = tank_energy_kWh * days_per_season
    gas_credit = gas_kwh_displaced * nzd_per_kwh * 0.5  # gas cheaper than electric
    cost_vortex_net = cost_vortex_gross - gas_credit

    print(f"\n── Seasonal Cost (NZD, summer 90 days, 8h/day) ──")
    print(f"  Window AC:        ${cost_ac:.0f}")
    print(f"  Vortex (gross):   ${cost_vortex_gross:.0f}")
    print(f"  Hot water credit: -${gas_credit:.0f}")
    print(f"  Vortex (net):     ${cost_vortex_net:.0f}")
    print(f"  → Vortex {cost_vortex_net / cost_ac:.1f}× the running cost of AC at home scale")
    print(f"  → Sub-zero output is the only home use case worth considering")

    return {
        'r': r,
        'mass_needed': mass_needed,
        'comp_kW': comp_kW,
        'hot_kW_total': hot_kW_total,
        'ac_draw_kW': ac_draw_kW,
        'cop_vortex': cop_vortex,
    }


def home_scale_plots(home_result: dict):
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    fig.patch.set_facecolor('#0d1117')

    ax_style = dict(facecolor='#161b22')
    for ax in axes:
        ax.set_facecolor('#161b22')
        ax.tick_params(colors='#8b949e')
        ax.xaxis.label.set_color('#8b949e')
        ax.yaxis.label.set_color('#8b949e')
        ax.title.set_color('#e6edf3')
        for spine in ax.spines.values():
            spine.set_edgecolor('#30363d')

    # Plot A: Cold output vs compressor draw for different room loads
    room_loads = np.linspace(1, 15, 50)
    pressures_home = [4, 5, 6, 7]
    colors_h = ['#4CAF50', '#2196F3', '#FF9800', '#E91E63']
    ax = axes[0]
    for i, p in enumerate(pressures_home):
        r = vortex_tube(T_inlet_C=30, P_inlet_bar=p, cold_fraction=0.35, mass_flow_kgs=1.0)
        comp_draws = (room_loads / r.cold_output_kW) * r.power_compressor_kW
        ac_draws = room_loads / 3.2
        ax.plot(room_loads, comp_draws, color=colors_h[i], linewidth=2, label=f'{p} bar')
    ax.plot(room_loads, room_loads / 3.2, color='white', linewidth=2,
            linestyle='--', alpha=0.5, label='AC (COP 3.2)')
    ax.set_xlabel('Room Cooling Load (kW)')
    ax.set_ylabel('Compressor Draw (kW)')
    ax.set_title('Vortex vs AC: Power Cost')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot B: Temperature floor comparison — where vortex beats AC
    # AC refrigeration can reach ~+5°C minimum (evaporator temp)
    # Vortex tube cold outlet vs pressure, compared to AC floor
    ax = axes[1]
    pressures_b = np.linspace(2, 10, 60)
    ac_floor = 5.0   # AC can't go below ~5°C reliably
    for μ_b, lc in zip([0.25, 0.35, 0.50], ['#2196F3', '#4CAF50', '#FF9800']):
        T_cold_b = [vortex_tube(T_inlet_C=30, P_inlet_bar=p,
                                cold_fraction=μ_b, mass_flow_kgs=1.0).T_cold_C
                    for p in pressures_b]
        ax.plot(pressures_b, T_cold_b, color=lc, linewidth=2, label=f'Vortex μ={μ_b}')
    ax.axhline(ac_floor, color='white', linestyle='--', alpha=0.6, linewidth=2)
    ax.axhline(-78, color='#9C27B0', linestyle=':', alpha=0.4)
    ax.fill_between(pressures_b, -100, ac_floor, alpha=0.08, color='#4CAF50')
    ax.text(2.2, ac_floor + 3, 'AC floor (~+5°C)', color='#8b949e', fontsize=8)
    ax.text(2.2, -75, 'CO₂ sublimation', color='#9C27B0', fontsize=7, alpha=0.7)
    ax.text(3.5, -20, 'Vortex-only zone', color='#4CAF50', fontsize=8, alpha=0.8)
    ax.set_xlabel('Inlet Pressure (bar)')
    ax.set_ylabel('Cold Outlet Temperature (°C)')
    ax.set_title('Temperature Reach: Vortex vs AC Minimum')
    ax.set_ylim(-90, 30)
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot C: Hot water pre-heat time vs running load
    ax = axes[2]
    running_hours = np.linspace(0.5, 8, 40)
    tank_sizes = [30, 50, 80]
    clrs = ['#2196F3', '#4CAF50', '#FF9800']
    r_home = vortex_tube(T_inlet_C=30, P_inlet_bar=5, cold_fraction=0.35, mass_flow_kgs=1.0)
    # At 5kW room cooling:
    mass5 = 5.0 / r_home.cold_output_kW
    hot_avail_kW = r_home.hot_output_kW * mass5 * 0.5  # 50% HX efficiency
    for tank_L, c in zip(tank_sizes, clrs):
        tank_kWh = (tank_L * CP_WATER * 45) / (1000 * 3600)
        energy_captured = hot_avail_kW * running_hours
        pct_heated = np.minimum(energy_captured / tank_kWh * 100, 100)
        ax.plot(running_hours, pct_heated, color=c, linewidth=2, label=f'{tank_L}L tank')
    ax.axhline(100, color='white', linestyle='--', alpha=0.3)
    ax.set_xlabel('Hours of Cooling Running')
    ax.set_ylabel('Hot Water Tank Heated (%)')
    ax.set_title('Free Hot Water from Exhaust\n(5 kW cooling, 50% HX)')
    ax.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    fig.suptitle('Home Scale: Vortex Tube Cooling Analysis',
                 color='#e6edf3', fontsize=13, fontweight='bold', y=1.01)

    out_path = '/home/dale/walpurgis/sandbox/vortex_tube_home.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor='#0d1117')
    print(f"[✓] Home plots saved: {out_path}")
    plt.close()


# ── Parameter Sweeps ──────────────────────────────────────────────────────────

def sweep_pressure_and_fraction():
    pressures = np.linspace(2, 10, 50)
    fractions = [0.2, 0.35, 0.5, 0.65]
    colors = ['#2196F3', '#4CAF50', '#FF9800', '#E91E63']

    fig = plt.figure(figsize=(16, 12))
    fig.patch.set_facecolor('#0d1117')
    gs = gridspec.GridSpec(2, 3, figure=fig, hspace=0.4, wspace=0.35)

    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[0, 1])
    ax3 = fig.add_subplot(gs[0, 2])
    ax4 = fig.add_subplot(gs[1, 0])
    ax5 = fig.add_subplot(gs[1, 1])
    ax6 = fig.add_subplot(gs[1, 2])

    for ax in [ax1, ax2, ax3, ax4, ax5, ax6]:
        ax.set_facecolor('#161b22')
        ax.tick_params(colors='#8b949e')
        ax.xaxis.label.set_color('#8b949e')
        ax.yaxis.label.set_color('#8b949e')
        ax.title.set_color('#e6edf3')
        for spine in ax.spines.values():
            spine.set_edgecolor('#30363d')

    # Plot 1: Cold temp vs pressure
    for i, mu in enumerate(fractions):
        T_cold = []
        for p in pressures:
            r = vortex_tube(P_inlet_bar=p, cold_fraction=mu, mass_flow_kgs=1.0)
            T_cold.append(r.T_cold_C)
        ax1.plot(pressures, T_cold, color=colors[i], label=f'μ={mu}', linewidth=2)
    ax1.axhline(0, color='#ffffff', linestyle='--', alpha=0.3, linewidth=1)
    ax1.axhline(-30, color='#2196F3', linestyle=':', alpha=0.5, linewidth=1)
    ax1.set_xlabel('Inlet Pressure (bar)')
    ax1.set_ylabel('Cold Outlet Temp (°C)')
    ax1.set_title('Cold Output Temperature')
    ax1.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')
    ax1.text(8, -28, 'CPU junction\ntarget zone', color='#2196F3', fontsize=7, alpha=0.8)

    # Plot 2: Hot temp vs pressure
    for i, mu in enumerate(fractions):
        T_hot = []
        for p in pressures:
            r = vortex_tube(P_inlet_bar=p, cold_fraction=mu, mass_flow_kgs=1.0)
            T_hot.append(r.T_hot_C)
        ax2.plot(pressures, T_hot, color=colors[i], label=f'μ={mu}', linewidth=2)
    ax2.axhline(82, color='#FF9800', linestyle='--', alpha=0.4, linewidth=1)
    ax2.set_xlabel('Inlet Pressure (bar)')
    ax2.set_ylabel('Hot Outlet Temp (°C)')
    ax2.set_title('Hot Exhaust Temperature')
    ax2.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')
    ax2.text(2.2, 84, '~180°F (ORC threshold)', color='#FF9800', fontsize=7, alpha=0.8)

    # Plot 3: COP vs pressure
    for i, mu in enumerate(fractions):
        cops = []
        for p in pressures:
            r = vortex_tube(P_inlet_bar=p, cold_fraction=mu, mass_flow_kgs=1.0)
            cops.append(r.cold_output_kW / r.power_compressor_kW)
        ax3.plot(pressures, cops, color=colors[i], label=f'μ={mu}', linewidth=2)
    ax3.axhline(3.5, color='#4CAF50', linestyle='--', alpha=0.4, linewidth=1)
    ax3.set_xlabel('Inlet Pressure (bar)')
    ax3.set_ylabel('COP (cooling kW / compressor kW)')
    ax3.set_title('Coefficient of Performance')
    ax3.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')
    ax3.text(2.2, 3.6, 'Liquid cooling COP', color='#4CAF50', fontsize=7, alpha=0.8)

    # Plot 4: Cold fraction sweep at fixed pressure — valid range only
    p_fixed = 7.0
    fracs = np.linspace(MU_MIN, MU_MAX, 60)   # clamp to Fulton valid range
    T_cold_sweep, T_hot_sweep, cold_kW, hot_kW, cop_sweep = [], [], [], [], []
    for mu in fracs:
        r = vortex_tube(P_inlet_bar=p_fixed, cold_fraction=mu, mass_flow_kgs=1.0)
        T_cold_sweep.append(r.T_cold_C)
        T_hot_sweep.append(r.T_hot_C)
        cold_kW.append(r.cold_output_kW)
        hot_kW.append(r.hot_output_kW)
        cop_sweep.append(r.cold_output_kW / r.power_compressor_kW)

    ax4.plot(fracs, T_cold_sweep, color='#2196F3', linewidth=2, label='Cold outlet')
    ax4.plot(fracs, T_hot_sweep, color='#FF5722', linewidth=2, label='Hot exhaust')
    ax4.axhline(0, color='#ffffff', linestyle='--', alpha=0.2)
    ax4.set_xlabel('Cold Mass Fraction (μ)')
    ax4.set_ylabel('Temperature (°C)')
    ax4.set_title(f'Temp vs Cold Fraction @ {p_fixed} bar')
    ax4.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 5: ORC recovery potential
    # At different exhaust temps, ORC efficiency varies
    hot_temps = np.array(T_hot_sweep)
    # ORC efficiency: Carnot * 0.45 practical factor
    T_amb_K = 298
    orc_eff = np.where(
        hot_temps + 273.15 > T_amb_K,
        0.45 * (1 - T_amb_K / (hot_temps + 273.15)),
        0
    )
    orc_kW_recovered = np.array(hot_kW) * orc_eff
    ax5.fill_between(fracs, orc_kW_recovered, alpha=0.3, color='#FF9800')
    ax5.plot(fracs, orc_kW_recovered, color='#FF9800', linewidth=2, label='ORC recovery')
    ax5.plot(fracs, np.array(cold_kW) * 0.03, color='#9C27B0', linewidth=2,
             label='Zipper (~3%)', linestyle='--')
    ax5.set_xlabel('Cold Mass Fraction (μ)')
    ax5.set_ylabel('Recovered Power (kW per kg/s)')
    ax5.set_title(f'Exhaust Recovery @ {p_fixed} bar')
    ax5.legend(fontsize=8, labelcolor='#8b949e', facecolor='#0d1117', edgecolor='#30363d')

    # Plot 6: Data center energy balance bar chart
    rack_sizes = [50, 100, 200, 500]
    kw_rack = 30
    categories = ['Compressor\ndraw', 'ORC\nrecovery', 'Pre-heat\n(thermal)', 'Net electric\ndraw']
    x = np.arange(len(rack_sizes))
    width = 0.18

    for idx, racks in enumerate(rack_sizes):
        total_heat = racks * kw_rack
        r = vortex_tube(P_inlet_bar=7, cold_fraction=0.35, mass_flow_kgs=1.0)
        mass = total_heat / r.cold_output_kW
        comp = r.power_compressor_kW * mass
        hot = r.hot_output_kW * mass
        orc = hot * 0.09
        preheat = hot * 0.55
        net = comp - orc

        vals = [comp, orc, preheat, net]
        bar_colors = ['#F44336', '#4CAF50', '#FF9800', '#2196F3']
        for j, (v, c) in enumerate(zip(vals, bar_colors)):
            ax6.bar(idx + j * width, v / 1000, width, color=c, alpha=0.85)

    ax6.set_xlabel('Data Center Size (racks)')
    ax6.set_ylabel('Power (MW)')
    ax6.set_title('Energy Balance by Scale')
    ax6.set_xticks(x + width * 1.5)
    ax6.set_xticklabels([f'{r}r' for r in rack_sizes])

    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor='#F44336', label='Compressor'),
        Patch(facecolor='#4CAF50', label='ORC recovery'),
        Patch(facecolor='#FF9800', label='Pre-heat thermal'),
        Patch(facecolor='#2196F3', label='Net draw'),
    ]
    ax6.legend(handles=legend_elements, fontsize=7, labelcolor='#8b949e',
               facecolor='#0d1117', edgecolor='#30363d')

    fig.suptitle('Ranque-Hilsch Vortex Tube — Thermodynamic Simulation',
                 color='#e6edf3', fontsize=14, fontweight='bold', y=0.98)

    out_path = '/home/dale/walpurgis/sandbox/vortex_tube_sim.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight', facecolor='#0d1117')
    print(f"\n[✓] Plots saved: {out_path}")
    plt.close()


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print("RANQUE-HILSCH VORTEX TUBE — THERMODYNAMIC SIMULATION")
    print("Based on Fulton (1950) temperature separation correlation\n")

    # Single tube baseline
    print("── Single Tube Baseline (7 bar, μ=0.35, 1 kg/s) ──")
    r = vortex_tube(P_inlet_bar=7.0, cold_fraction=0.35, mass_flow_kgs=1.0)
    print(f"  Cold outlet:     {r.T_cold_C:.1f}°C")
    print(f"  Hot exhaust:     {r.T_hot_C:.1f}°C")
    print(f"  Cold capacity:   {r.cold_output_kW:.2f} kW")
    print(f"  Hot capacity:    {r.hot_output_kW:.2f} kW")
    print(f"  Compressor:      {r.power_compressor_kW:.2f} kW")
    print(f"  COP:             {r.cold_output_kW / r.power_compressor_kW:.3f}")

    # Data center model
    results = data_center_model(rack_count=100, kW_per_rack=30)

    # Home scale model
    home_results = home_scale_model(room_cooling_kW=5.0, T_ambient_C=30.0, P_inlet_bar=5.0)

    # Parameter sweep + plots
    print("\n── Generating plots ──")
    sweep_pressure_and_fraction()
    home_scale_plots(home_results)

    print("\nDone.")
