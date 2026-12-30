# sea-mlir-bench

Public benchmark set for [sea-mlir](https://github.com/seahorn/sea-mlir)'s
VC generator (`sea-vc`): verification tasks as `sea.program` MLIR files with
expected verdicts. Benchmarks are kept outside the sea-mlir repository (they
do not ship with it) and are connected to a sea-mlir checkout on demand.

## Layout

    <family>/<job>.mlir        one verification task (main as sea.program)
    <family>/manifest.yaml     per job: expected verdict, tier, time, tags,
                               per-job sea-vc args, export provenance
    <family>/PROVENANCE.md     where the jobs come from, how they were made
    <family>/harness/          harness sources (application families)
    tools/export/              the scripts that exported the application families,
                               and the SMT-LIB export

| family | jobs | source | license |
|---|---|---|---|
| `vcc` | aws-c-common proof harnesses (verify-c-common) | awslabs/aws-c-common | Apache-2.0 |
| `firedancer` | FD-FRAG, FD-FRAG step, TX-PARSE, HPACK, H2FC (+ blowup repros) | firedancer-io/firedancer | Apache-2.0 (+ nghttp2 MIT parts) |
| `stellar` | C ports of stellar-core components (ST-SCOPE, TTL, PART, CONF, FEE, VAL) | stellar/stellar-core | Apache-2.0 |
| `nki` | NKI kernels (gather, dynamic-shape add, scatter-add) traced into sea.program by the NK-SHIM harness | aws-neuron/nki-library | Apache-2.0 |
| `crafted` | crafted array benchmarks (bAnd, bOr, mapsum, mapavg, xor), adapted from SV-COMP tasks | verify-c-common fork | Apache-2.0 |

`bench.py suites` (in sea-mlir) prints the current counts per tier and verdict.

## Manifest

```yaml
family: firedancer
license: ...
sources: {...}                 # upstream repositories and commits
defaults:                      # the configuration the verdicts were established with
  args: [--lower, --seam, --widen-memory=4]
  timeout: 900                 # seconds
  mem: 16384                   # MB (RLIMIT_AS)
established: {...}             # sea-mlir commit, sea-vc sha256, date, par, config
jobs:
  frag-spec-K1:
    expected: unsat            # sat | unsat | unknown-ok (not solved when established)
    tier: quick                # smoke <5 s | quick <60 s | full <900 s | hard (tracked, not gated)
    time: 12.3                 # wall seconds when established
    harness-expected: unsat    # the harness author's expectation (when the harness states one)
    tags: [proof]              # proof | reach | mutant | blowup-regression | inb-regression | unsafe | mem-fill | canary
    args: [--ptr-mode=address] # appended to the configuration's args
    mutant: ...                # the mutant applied (sed script under harness/mutants)
    premise-class: B           # B | C: the --seam pointer premises may fail on its counterexamples
    export: {...}              # how the .mlir was produced
    sha256: ...                # of the .mlir
```

Expected verdicts are observations of sea-mlir's default configuration
(`--lower --seam`, `--widen-memory=4` for the C applications, `=8` for vcc)
at the commit recorded under `established`, cross-checked against the
harness authors' expectations. A `mutant` job is a deliberately broken
variant of the code under test (expected `sat`, unless the mutant is
equivalent on the bounded harness).

A job whose counterexamples may leave their object (a mutant that drops a
precondition, a shifted index) declares `premise-class`: `sea-vc --seam`
assumes the pointer premises (A-SEP, A-NULL, A-NOWRAP), and which model the
solver returns decides whether the replay is clean. Class B: some
counterexample keeps the premises (sat required); class C: every
counterexample violates them (sat or unsat). Absent: class A, the exact
verdict with a clean replay. The rule and what the gate accepts are in
sea-mlir's `docs/Benchmarks.md` (premise classes). Declared today: the NKI
gather / gather-hw / dyn `nopre`, scatter `nopre-range` and gather
`mut-src-shift` mutants (class B; scatter `nopre-unique` stays in bounds
and is undeclared). `widthof-blowup-dyn-add-M4H4-nopre` (hard,
`unknown-ok`) is undeclared on purpose: its replay mismatch is a Mem-SSA
no-clobber one, not a premise question.

## Use with sea-mlir

In a sea-mlir checkout (needs `just` and Python 3 with PyYAML):

```sh
# once per machine: where the benchmark repos are (URL or local path)
cat > bench/sources.local.yaml <<EOF
sources:
  public: https://github.com/seahorn/sea-mlir-bench.git
EOF
just bench-connect          # -> bench/work/public
just bench-list             # families, tiers, verdicts
just bench-smoke            # the smoke gate
just bench-gate quick       # quick gate (smoke + quick jobs)
```

Gate records are committed in sea-mlir under `bench/gates/`. See
sea-mlir's `docs/Benchmarks.md` and `python3 utils/bench.py --agent`.

## SMT-LIB files

The queries of a selection of the jobs are also available as SMT-LIB files, for
work on bit-vector solvers and rewriting; no sea-mlir tool is needed to use
them. Each file is one `(check-sat)` in standard SMT-LIB, logic QF_BV, with the
expected answer, license, source project, sea-mlir version and arguments as
`set-info`. There are two variants: `simplified/`, the query `sea-vc` gives to
its solver, and `less-simplified/`, made with `--seam-simplify=0`, without its
bit-vector and Boolean rules (the memory rules still run; a few jobs are left
out for size).

The files are not in the repository. They are attached to the
[releases](https://github.com/seahorn/sea-mlir-bench/releases) named
`smt2-<sea-mlir version>`, as `sea-mlir-bench-smt2-<sea-mlir version>.tar.gz`
with a README and an `index.tsv` per variant.

Start with these; they have heavy sharing or nested sums (`start-here` in the
index):

- `vcc/`: `hash_table_eq`, `ring_buffer_acquire_up_to2`, `ring_buffer_release2`
- `firedancer/`: `txn-mut-writable-strict`, `txn-mut-maxacct`,
  `txn-pf-v1-reach`, `txn-pf-v1-reach-acct`, `txn-pf-v1-spec`, `h2fc-tx-proof`
- `stellar/`: `part-inb-dead-unroll`

To make the files again (Linux, Python 3 with PyYAML, GNU tar), with the
`sea-vc` of the release's version:

```sh
tools/export/pack_smt2.sh <sea-vc> <output directory>       # both variants and the archive
tools/export/export_smt2.py --sea-vc <sea-vc> --out <dir>   # one variant; --help for the options
tools/export/check_smt2.py <dir> --z3 <z3>                  # parse, compare the answers
```

`tools/export/smt2-jobs.yaml` is the list of the jobs. The files have the
licenses of the jobs they are made from (next section); the archive carries the
`LICENSE*`, `COPYING-stellar-core` and `NOTICE*` files of this repository.

## Licenses

The `.mlir` files are compiled from third-party code together with harness
code (assumptions, assertions, ghost state) written for sea-mlir. Each file
is a derived work of the upstream code it contains and is distributed under
that code's license:

- `vcc/`: aws-c-common, Apache-2.0 (`LICENSE`, `NOTICE-aws-c-common`);
  harnesses from seahorn/verify-c-common, Apache-2.0.
- `nki/`: aws-neuron/nki-library (ad2f1b9), Apache-2.0
  (`LICENSE-nki-library`, `NOTICE-nki-library`); traced by the NK-SHIM
  harness (Apache-2.0).
- `crafted/`: array benchmarks adapted from SV-COMP tasks in a
  verify-c-common fork; distributed under Apache-2.0 (`LICENSE`).
- `firedancer/`: Firedancer, Apache-2.0 (`LICENSE-firedancer`,
  `NOTICE-firedancer`); the HPACK jobs also contain nghttp2's Huffman decoder
  (MIT, reproduced in `NOTICE-firedancer`).
- `stellar/`: hand ports of stellar-core C++ to C (modified versions in the
  sense of Apache-2.0 section 4), Apache-2.0 (`LICENSE`, `COPYING-stellar-core`).

Harness sources, mutants, proof overlays, manifests and tools in this
repository: Apache-2.0 (`LICENSE`).
See `NOTICE`.
