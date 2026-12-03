# Attribution

Does the PR credit what it drew on, and is every credit real? Uses `request_changes`, and may
`block` when required credit is clearly absent or a citation is fabricated.

- **Methods.** A reconstruction method, a correction or unfolding technique, a statistical
  construction or a definition taken from the literature is cited where it is implemented, by
  the reference the plan gives for it or, where the plan gives none, by its original
  publication.
- **Generators, tunes, parton distributions and other physics inputs** are cited as their
  authors ask, with the version that was used. The plan's `external_inputs` name the source of
  each number; the code and the note carry the same source.
- **Data.** A simulation campaign is identified by its tag and detector configuration. A
  published measurement is cited by its publication and its HEPData record with version. An
  open-data release is cited by its DOI, and any citation or licence terms attached to the
  release are followed.
- **Code.** Material copied or closely adapted from the benchmark repositories, from EICrecon,
  from another collaboration's analysis code or from a tutorial is credited in the file, and its
  licence permits the use. Watch for laundering: the same sequence of steps, the same variable
  names or the same idiosyncratic constants as an identifiable source are enough to require
  credit, even with no line copied verbatim.
- **Every citation must be checkable.** An AI author can produce a reference that looks right
  and does not exist, or that exists and does not say what it is cited for. Compare each
  citation against the plan's reference list. For one the plan does not carry, require an
  identifier (DOI or arXiv number), and flag any whose authors, title, journal and year do not
  fit together.
- Do not invent attribution requirements for routine work that draws on nothing in particular,
  and do not ask for a citation for standard library calls.
- Do not credit the project's own plan in the code. It is credited in the PR description, in
  the mandatory `Analysis: <Area>/<AnalysisName>` line.

## Verdict

- `block` when the PR copies or closely follows identifiable existing work with no credit, uses
  data or code in breach of its stated terms, or cites a reference that cannot exist as given.
- `request_changes` when a method, input or dataset is used without its citation, when a source
  is named in the description but not in the code or the note, or when a citation lacks an
  identifier that would let a reader check it.
- `approve` when the work credits its methods, inputs, data and code sources, and each credit
  can be checked.
