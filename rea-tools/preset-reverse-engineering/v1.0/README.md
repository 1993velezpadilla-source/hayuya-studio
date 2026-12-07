# REA Preset Reverse Engineering v1.0
Archived reference: precision-c-reference.yml (Round 11, commit b918be722138caba53aac08d179282a3816ffe5c). This is an inactive reference, not a universal executable.
## Reuse
1. Copy to a new private branch and workflow; use Windows-2022 x64 for Windows VST3. Use only authorized binaries and presets. Replace download URL, expected size, SHA256 and official preset archive URL; verify against original.
2. Keep Python 3.12 x64, pedalboard 0.9.23, numpy 2.3.5, soundfile 0.13.1. Load with initialization_timeout=30; record activation separately.
3. Enumerate controls and preset files. Attempt supported preset loading first. Discover each format and state layout independently; never reuse FC2p magic, offsets 83–267, count 46 or folder Pro-C 2 blindly.
4. Probe controls individually, process audio before reading state, verify slot mapping and collisions. Sweep normalized controls and record stored values, units, display and raw values. Validate monotonic segments and discrete choices.
5. Convert via calibrated controls; measure residual per parameter, flag unsupported formats, ambiguous mappings and nonfinite values. State roundtrip alone does not prove controller synchronization or sonic equivalence.
6. Map to native target units, ranges and styles, explicitly report unsupported controls. Test preset recall, undo, automation, state persistence and DSP regression. No DSP modifications merely to import presets.
7. Upload JSON evidence only; always clean up commercial binary. Do not bypass licensing or redistribute proprietary binaries or preset libraries without permission.
## Status
Round 10 workflow 47886114236 completed successfully; Round 11 conversion validation pending at archival time. The archived workflow is plugin-specific and not yet certified for other plugins.
