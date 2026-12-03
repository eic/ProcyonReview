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

## Stand-ins for what the stack lacks

Where the shared EIC software lacks a capability a target needs, the analysis builds it, and
declares it in `procyon/stack_gaps.yaml` so that a human can ask the upstream project for the
shared version (`analyses/README.md` of the code repo defines the declaration; the plans
checkout holds the register of requests in `StackRequests/requests.yaml`, where the pinned
commit has one). Hold a PR that adds or changes such code to this:

- **Is it a gap at all?** Search the staged sources and the plan's inputs for the capability
  before accepting the declaration. If the pinned stack provides it, the stand-in is a
  duplicate: `block`, as above, and the declaration goes with it.
- **Is every stand-in declared?** New code that does what a reconstruction algorithm, a
  data-model quantity, or a tool of the container would do for every analysis, and is not in
  `procyon/stack_gaps.yaml`, is `request_changes`: name the code and where the shared version
  would belong. Code specific to one analysis, or shared only among Procyon's analyses, is not a
  gap, and declaring it is itself a finding.
- **Is the declaration true?** `paths` lists the whole stand-in and nothing that would stay if
  the stack provided the capability. `summary` and `interface` describe what the code does, in
  the stack's own names for collections and types, and state no result. `validation` points at
  what actually tests it. `needed_by` names targets that need it. A declaration that would
  mislead the upstream maintainer who reads the request drawn from it is `request_changes`.
- **Is it shaped to be replaced?** The stand-in sits behind one interface, in one place, so that
  adopting the upstream version deletes it and changes its callers in one line each. A stand-in
  smeared through the analysis is `request_changes`.
- **Has the stack caught up?** If the register records the request as `delivered`, and the plan
  at the pinned commit pins a release that carries the capability and tells the analysis to
  consume it, the stand-in must be gone in this PR: `block` while it remains. A `delivered`
  entry alone, with the plan not yet amended, changes nothing: the plan decides what runs.

No finding may ask the author to file anything upstream, to edit the register, or to wait for
an upstream project. Those are human acts.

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
