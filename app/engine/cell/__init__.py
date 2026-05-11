"""Cell layer for the LCOH plant engine.

This package owns the electrochemistry primitives that were originally part of
the reference codebase (`docs/reference_code/A-LCOH-software/modules/`):
the `Membrane`, `Catalyst`, and `Electrolysis_cell` classes plus the pure
physics functions in `echem`. Stage 2 of the engine imports directly from this
package, eliminating the runtime dependency on the refcode bind-mount for the
cell layer. Names (methods, attributes, dict keys) are preserved verbatim from
the refcode so the still-unmigrated `Train_stacks` / `Plant_operation` objects
keep working unchanged.
"""
