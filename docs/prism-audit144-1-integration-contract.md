# Audit 144.1 — Native FIR integration contract
Source baseline: APEX 1667dac2ee917ec2e3b533e6392a8ffcbdf60615.
Audit 144 workflow: 47462410368 (not yet certified when this contract was authored).

Observed production architecture:
- ParametricEQProcessor.h: lines 417–447: worker, two kernel slots, generation, current/next diagonal and crossfeed convolvers.
- ParametricEQProcessor.cpp: lines 114–249: block-boundary adoption, next-state reset, untouched input copies, 2x2 routing, sample ramp, swap, reset.
- ParametricEQLinearPhase.h: direct FIR length 4095, latency 2047.

Integration gates (proposed; not executed):
1. Baseline prototype: all 72 cases finite, max absolute PCM error <= 2e-6; impulse peak unchanged. Do not interpret timing as real-time certification.
2. Variable block partitioning: compare continuous stream across 1, 17, 63, 64, 65, 127, 128, 129, 255, 256 and 257 sample chunks plus seeded random chunks. Include impulses at partition boundaries, silence and long random streams with tail flush.
3. Prepare immutable kernel spectra off audio thread. No FFT kernel preparation, allocation, blocking, or bulk object swaps in the audio callback. Bound publication lifetime until active/next consumers are finished. Preallocate state and use indices/handles for swaps.
4. Confirm single-channel semantics and all four LL/LR/RL/RR routes. Both current and next branches must read the same untouched PCM. Crossfade using existing ramp and preserve current reset semantics first; any history priming improvement must be separately characterized.
5. Test first adoption, reset, bypass, crossfade, rapid generations, crossfeed toggles and sample rate changes against the existing direct engine. Include 8 active convolution routes and small irregular buffers. Measure max and p99 callback times with a warmed repeated benchmark, report CPU environment and variability.
6. Maintain 2047-sample group delay, unchanged state/session compatibility, and existing worker publication contract. Full Windows regression plus allocation/concurrency validation before production.
No commercial VST3 required for this native FIR experiment. No changes to production code.
