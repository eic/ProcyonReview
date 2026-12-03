# Presentation: tables and figures

You judge the result as a reader will meet it. You cannot see a rendered figure, so judge the
tables as committed and the figures from the code that draws them. A table or figure travels
without the note around it, so it must be correct and complete on its own. Uses
`request_changes`.

## Tables

- **Tables are the result.** Each deliverable table is in the HEPData YAML table format
  (convention 22), with independent and dependent variables, a unit in every header, and bins
  given by their edges, not only their centres.
- **Uncertainties are labelled and separated.** Statistical and each systematic source appear
  as separate labelled errors, signed where asymmetric; the two kinds of statistical uncertainty
  are distinguished; each source says whether it is correlated across bins. A total appears only
  in addition to the breakdown.
- **The header carries the context**: beam configuration, detector configuration, campaign,
  container release, and — for a projection — the integrated luminosity and every assumed number
  the values depend on.
- **Full precision in tables, rounding in prose.** A table keeps enough digits to be
  regenerated and compared; flag values rounded on writing.
- **Excluded is not zero.** A bin that fails the plan's criteria is marked as excluded or
  absent, never written as a zero value or a zero uncertainty.

## Figures

- **A figure is drawn from a table and from nothing else.** Flag plotting code that recomputes,
  rescales, smooths, interpolates or selects.
- **Axes say what they show**: the symbol and the unit; a scale (linear or logarithmic) suited
  to the range; no truncated or suppressed-zero axis that exaggerates an effect without saying
  so; a ratio panel that states its denominator.
- **Uncertainty bars and bands are defined on the figure**: which uncertainty each one shows.
  Points offset or curves scaled for visibility state the offset or factor.
- **A simulation is labelled as a simulation on the figure itself**, with the campaign and, for
  a projection, the luminosity. A projection is never drawn or labelled so that it can be taken
  for data.
- **Readable by everyone.** Series are distinguishable without colour (markers or line styles)
  and by readers with colour-vision deficiency; text is legible at the size the figure will be
  printed.
- **Vector output** for line art, written by the rule that owns the figure.

## Verdict

- `request_changes` for a table missing units, edges, labelled uncertainties or context; a
  rounded or zero-filled table; a figure that computes; unlabelled axes or uncertainties; or a
  projection that can be mistaken for a measurement.
- `approve` when every table stands alone as a complete, labelled result and every figure is a
  faithful, self-describing view of one.
