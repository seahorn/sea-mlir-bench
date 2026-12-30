# sea-mlir-bench as SMT-LIB

Queries that `sea-vc` (https://github.com/seahorn/sea-mlir) generates for jobs
of https://github.com/seahorn/sea-mlir-bench. No sea-mlir tool is needed to
use them.

    simplified/<family>/<job>.smt2       the query sea-vc gives to its solver
    less-simplified/<family>/<job>.smt2  the same job without sea-vc's
                                         bit-vector and Boolean rules
    <variant>/index.tsv                  one line per file

Each file is one `(check-sat)` in standard SMT-LIB, logic QF_BV: no arrays, no
solver-specific functions. `unsat` means the property of the job holds, `sat`
that it is violated (many jobs are deliberately broken variants of the code) or
that a point in the code is reachable.

- `less-simplified` is made with `--seam-simplify=0`. The memory rules still
  run in both variants: they turn loads and stores into bit-vector terms. A few
  jobs are left out of it for size.
- `(set-info :status ...)` is the expected answer: that of the benchmark's
  manifest, else one on which z3 and Bitwuzla agree, else `unknown`.
- `(set-info :source ...)` has the job, the source project, the sea-mlir
  version and the arguments; `(set-info :license ...)` the license.
- `index.tsv` has the same data as columns, with size, SHA-256, and
  `start-here` = `yes` for a small subset with heavy sharing or nested sums.
  `nonstandard` names constructs outside standard SMT-LIB (`-`: none).

Terms are shared through `let`. The largest files have about 250,000 distinct
terms, and written as trees some would have more than 10^30 nodes, so a reader
must keep the sharing.

## Licenses

Each file is derived from the code of its source project and is distributed
under that project's license: Apache-2.0 for all families; the
`firedancer/hpack-*` files also contain data and code of nghttp2 (MIT). The
texts are in `LICENSE*`, `COPYING-stellar-core` and `NOTICE*`; `NOTICE` says
which project each family comes from.
