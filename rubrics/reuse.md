# Reuse and duplication

Pull requests must not rebuild what already exists: in the reconstructed output the plan tells
the analysis to consume, in the software of the pinned container, in Procyon's shared library, or
in another Procyon analysis. A private reimplementation of standard machinery is where factor
errors and convention mismatches come from, and each copy has to be validated and maintained
separately.

A new piece of code that a located existing implementation directly replaces should result in a
`block` review; every other form of duplication below is `request_changes`.

## Detecting potential duplication

The paths of everything the runner staged for you are in your context. Search what you have:
always the code checkout (the shared library under `procyon/` and every analysis under
`analyses/`) and the plans checkout, and any source tree of the software stack the runner
provides.

- **Against the plan.** Where the plan names a collection or tool to consume, check that the
  code consumes it. A hand-computed quantity that the plan says to read from the reconstructed
  output is duplication of the first kind.
- **Against the shared library.** For each new function, search `procyon/` for one with the
  same content under another name: kinematic variables, frame transformations, sample
  combination and weights, binning helpers, table writers, statistical helpers.
- **Against other analyses.** Grep `analyses/` for the new code's distinctive identifiers and
  shapes. A near-clone in a second analysis should be factored into the shared library, used by
  both, in this PR.
- **Against the ecosystem.** Four-vector algebra, histogramming with weights, jet finding, fits
  and likelihoods, unfolding, parton-distribution access, particle properties and physical
  constants, special functions and statistical distributions, and the reading of the event data
  model all have established implementations. For each one the code writes by hand, check the
  code's own imports and the staged sources for the library that already does it. Do not assert
  that a library is available unless you can show it in the workspace.
- **Within the diff.** Two functions that differ by a constant or a column name; a helper
  restating one a few files away; the same selection written out in several rules.
- Treat compatibility-only wrappers, forwarding modules and duplicate rules as duplication, and
  require their deletion.

## What is not duplication

A reimplementation the plan asks for by name — typically an analysis-level version of an
upstream reconstruction, so that systematic variations can be propagated through it — is the
target, not a duplicate. It still has to be validated against the upstream quantity exactly as
the plan specifies, and used only for the purpose the plan gives it.

## Rejecting it

Every finding must name the located replacement and say exactly how to use it: the function,
the collection, or the import, with the path where you found it. Make sure every assertion of
duplication is backed by an explicit reference from your own search; do not ask the author to
search.

## Verdict

- `block` on code that an existing, located implementation directly replaces.
- `request_changes` for near-clones to be factored out, special cases of an existing general
  function, and scaffolding that re-derives what a located helper already provides.
- `approve` when the PR adds genuinely new material and reuses existing implementations where
  it can.
