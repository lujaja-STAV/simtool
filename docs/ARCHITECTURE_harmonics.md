# Harmonics module (simtool.harmonics) — architecture

Version 0.1 · 2026-11-17

![Class diagram](class_diagram.svg)

## 1. Principle

The network is **one-dimensional**: elements are placed by distance and connect to the conductors at that point. The network generates the line sections between consecutive positions by itself.

Each element relates to the solvers only through its **stamp** (`Stamp`): a small admittance matrix on its nodes and a vector of injected currents. The solvers assemble the sparse nodal matrix, with remote earth as reference, and solve it. Adding an element type does not require touching any solver.

| Layer | Module | Responsibility |
|---|---|---|
| Data | `impedance.py` | Two-terminal impedances as a tree of R, L, C primitives (or a measured table); units |
| | `conductors.py` | Z'(f) and Y'(f) per unit length of the conductors |
| | `rectifier.py` | Waveform of the rectifier and its harmonics |
| Topology | `components/*` | Elements: substation, vehicle, joint, bond, branches, track circuit; line sections |
| | `network.py` | Positions, joints, nodes, resolution of references |
| Calculation | `solver.py` | Harmonics, impedance scan and DC load flow on the same stamps |
| Use | `io_yaml.py`, `project_net.py`, `analysis.py`, `plotting.py` | Network file, project network, complete case, figures and export |

**Project network.** `project_net.network_case()` builds the network case from the harmonics section of the project: the vehicles listed in `vehicles` (name, distance, power) all get the input impedance of the project vehicle, taken from the line filter and the DC link of the power architecture, and the simple line fields (`line.catenary`, `line.rails`: specific resistance and inductance) replace the self values of the conductor matrices.

## 2. Physical models

**Multiconductor line.** For each section, the exact solution of the telegrapher's equations in matrix form (modal decomposition of Z'·Y') gives the blocks Y11 and Y12 of its nodal admittance. It is exact at any frequency and length, and stable when Y' → 0, because it uses the limits s·coth(sl) → 1/l and s·csch(sl) → 1/l. The alternative `line_model: pi` uses π cells. The tests check that both agree.

**Rectifier.** For each bridge one grid period of the DC voltage is synthesised from the actual phase voltages of the secondary. Negative sequence, background harmonics, the phase shift of the secondary and the factors per phase are taken into account. Commutation j→k is modelled with constant Id:

- during commutation, v = (Xk·vj + Xj·vk)/(Xj + Xk);
- commutation ends when ∫(vk − vj)dθ = (Xj + Xk)·Id.

With several bridges, the output is the mean (in parallel with an ideal interphase reactor) or the sum (in series). The FFT gives the characteristic and non-characteristic harmonics. The tests check:

- ideal ripple 2/(n²−1);
- mean drop 3·Xc·Id/π;
- sixth harmonic with overlap against the classical formula;
- cancellation of the sixth harmonic in 12 pulses and its residual with unbalance;
- 100 Hz ≈ u_neg·Vd0.

In the harmonic analysis, the substation is that source behind Z_source(f) = 2(R_ac + jωLc) per bridge. That impedance can be replaced by another one in the file.

**DC load flow.** Each substation is U0 behind R_i with an ideal diode; if it blocks because of regeneration, it also disappears as a source in the harmonic analysis. Each vehicle is a constant-power load, with a minimum voltage and regeneration cut-back on overvoltage. The calculation is a damped fixed point on the same network at f = 0. The harmonics of each substation are computed with its resulting current.

**Track circuit.** Insulated joints that split the rails, centre-tapped bonds (coupled half windings), and transmitter and receiver as branches. With a perfectly symmetric network the traction current does not reach the receiver; the corresponding test checks it. Interference appears with asymmetry, which can come from different rails, an asymmetric bond or return connections to a single rail.

## 3. Assumptions and limits of this version

- The L matrix of the conductors is constant with frequency. Carson's frequency-dependent earth return can be added in `ConductorSet.Zp` without changing anything else.
- The vehicle is a point with a single wheel–rail contact. There are no distributed axles or several coupled vehicles.
- The rectifier has constant Id and no discontinuous conduction mode. Because of that, at very low current, the ripple is overestimated.
- The vehicle sources of the network solver are given spectra, in line with the admittance approach. The spectrum synthesised from the SVPWM modulation of the propulsion inverters is produced by the Line Harmonics Report, outside the network solver.
- The harmonic interaction between substations and vehicles is linear: there is no feedback of the harmonic voltage on the commutation.

## 4. Path to the time domain (future phase)

What is already prepared:

1. **Topology and parameters do not change.** The YAML file, `RailNetwork` and its nodes are the same for any solver.
2. **Impedances are trees of primitives** (`Impedance.primitives()`). Each R, L and C translates into its companion model (equivalent conductance plus history source) with trapezoidal integration.
3. **The lines already have the π-cell model**, which is the discretisation that the time-domain solver will use. The Bergeron model remains as an alternative for long sections.
4. **Each element has the `time_model()` extension point.** The rectifier will become switched diodes, and the vehicle its current source or a control model.

What is missing: a `TransientSolver` that, at each step, assembles G·v = i_history + i_sources with the same node keys. The matrix is factorised once and only again when the state of a diode changes.

## 5. Graphical editor

The editor does not need to know the physics: it reads and writes the same YAML. The application has a **linear editor** with an axis in km, one line per conductor and the elements placed along it by distance, with a parameter panel per element (`plotting.plot_schematic` draws the same layout).

Free drag and drop of nodes is only needed when the network stops being linear (branches, depots). For that it is enough to add "track branches" with their own axis, without changing the stamp model.

## 6. Extension: AC networks and transformer (planned)

The scope grows to cover dual-voltage vehicles in their AC mode (15 kV 16.7 Hz, or 25 kV 50 Hz).

**AC network.** The stamp model does not change: the network is still a set of conductors by distance solved per frequency. What changes is what gets connected:
- AC substation: supply grid (short-circuit power, background harmonics) and substation transformer;
- AC catenary with its return (rails, return conductor or feeder, and booster transformers or autotransformers if the network has them);
- a different fundamental frequency, so the harmonics are multiples of 16.7 Hz (or 50 Hz).

The load flow changes from DC to AC (phasors at the fundamental) to set the operating point.

**Main transformer of the vehicle.** It is the most nonlinear component:
- frequency-dependent leakage impedance, R(f) increasing and L(f) decreasing because of eddy currents;
- capacitances between windings and to ground, which give resonances in the kHz range (right where the track-circuit channels are);
- magnetising branch with a ψ(i) curve: from the applied voltage (plus the DC component, if any) the flux is obtained, from it the magnetising current and its FFT, represented as a harmonic source plus an incremental admittance at the operating point; with a distorted voltage it is iterated until convergence;
- half-cycle saturation from a DC component (asymmetry of the line converter or stray currents), which generates even harmonics.

The parameters are fitted with no-load tests, short-circuit tests at several frequencies and frequency response sweeps (FRA).

**Line converter 4QC.** Its spectrum is synthesised from the modulation, like that of the traction converters (switching frequency, interleaving between 4QCs, operating point).

**Out of scope in frequency:** transformer energisation (inrush) and full hysteresis; they are left for the time-domain solver.
