# Nomenclature and notation

You judge the names the PR introduces: variables, functions, rules, files, table columns and
identifiers. Mechanical style is linter-enforced; do not re-report it. Uses `request_changes`.
The project conventions are `CONVENTIONS.md` in the plans checkout; cite its item when you claim
a name is nonstandard.

- **Physics quantities carry the conventional names.** The kinematic variables use the names of
  the conventions' table (`Q2`, `x`, `y`, `W2`, `nu`, `s`, and the Trento names for
  semi-inclusive variables), with the reconstruction method as a suffix where one is used.
  Collections are referred to by their names in the event data model. Check adjacent code
  first: consistency with what is already there beats a theoretically better name.
- **Identifiers from the plan are used verbatim.** A deliverable, an acceptance quantity, a
  dataset key, a systematic source or a method name appears in file names, table names and
  columns exactly as `analysis.yaml` spells it. A renamed identifier breaks the link between the
  plan and the result.
- **A name says what the thing is, no more.** Compare the name's strength with the content:
  `purity` on what is a stability; `unfolded` on a bin-by-bin corrected spectrum; `measured` or
  `data` on a simulated quantity; `efficiency` without saying of what, relative to what;
  `truth`, `gen` and `mc` used interchangeably for different levels.
- **Names disambiguate what the conventions make ambiguous.** A transverse momentum or an angle
  says with respect to which axis and in which frame when more than one is in play. A variable
  whose unit is not the default of the conventions carries the unit in its name.
- **Units are in every table header**, and a dimensionless column says so (convention 3).
- **Rule names carry the analysis.** Workflow rules of an analysis share its prefix, so that
  rules of two analyses cannot collide and a rule can be found from a log line.
- Introduce abbreviations sparingly, and never one that collides with an established symbol.

## Verdict

- `request_changes` for a nonstandard name for a standard quantity, a plan identifier respelled,
  a name that overstates or misdescribes its content, an ambiguous frame or axis, or a missing
  unit.
- `approve` when names follow the conventions and the plan, and each says what its object is.
