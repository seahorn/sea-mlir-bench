#!/usr/bin/env python3
"""Export benchmark jobs as SMT-LIB files.

For each job of the job list, runs `sea-vc <family>/<job>.mlir <the job's
arguments of <family>/manifest.yaml> --smt2` and writes
OUT/<family>/<job>.smt2, with the logic, source, license, expected answer,
sea-vc version and arguments at the top, and OUT/index.tsv, one line per file.
The output depends only on the inputs and on the sea-vc binary.

A job that cannot be exported is reported on stderr and left out of the index;
the exit status is then 1. Exit status 2: a bad argument or job list.

  export_smt2.py --sea-vc PATH --out OUT [--jobs LIST] [--only REGEX] [-j N]
                 [--extra-arg=ARG ...]
"""
import argparse
import hashlib
import re
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
# Standard SMT-LIB only; the logics are tried in this order. sea-vc warns
# (LOGIC_MISMATCH) when a query is outside the declared logic.
DIALECT = '--smt2-dialect=portable'
LOGICS = ['QF_BV', 'QF_ABV', 'ALL']
LOGIC_MISMATCH = 'smt2.logic-mismatch'
STATUS = {'sat': 'sat', 'unsat': 'unsat', 'unknown-ok': 'unknown'}
COLUMNS = ['file', 'family', 'job', 'status', 'start-here', 'logic', 'nonstandard', 'bytes', 'sha256',
           'license', 'source', 'sea-mlir', 'arguments']


class ExportError(Exception):
    pass


def fail(msg):
    print(f'export_smt2: {msg}', file=sys.stderr)
    sys.exit(2)


def tool_version(sea_vc):
    """`sea-mlir 0.15.0 (v0.15.0)`, from the first line of --version."""
    p = subprocess.run([sea_vc, '--version'], capture_output=True, text=True)
    m = re.match(r'sea-vc \((sea-mlir .*)\)$', p.stdout.partition('\n')[0])
    if p.returncode or not m:
        fail(f'no version from {sea_vc} --version')
    if 'dirty' in m[1]:
        fail(f'sea-vc is built from a modified checkout: {m[1]}')
    return m[1]


def load_jobs(path, only):
    """The selected jobs, in the order of the list."""
    spec = yaml.safe_load(path.read_text())
    listed = {f'{f}/{n}' for f, names in spec['jobs'].items() for n in names}
    start, answers = spec.get('start-here') or [], spec.get('status') or {}
    for name in [*start, *answers]:
        if name not in listed:
            fail(f'{path}: {name} is not under jobs')
    jobs = []
    for family, names in spec['jobs'].items():
        manifest = yaml.safe_load((ROOT / family / 'manifest.yaml').read_text())
        defaults = manifest.get('defaults') or {}
        about = spec['families'][family]
        for name in names:
            full = f'{family}/{name}'
            entry = manifest['jobs'].get(name)
            if entry is None:
                fail(f'{path}: {full} is not in {family}/manifest.yaml')
            if entry['expected'] not in STATUS:
                fail(f'{full}: expected: {entry["expected"]} in {family}/manifest.yaml')
            status = STATUS[entry['expected']]
            if full in answers:
                if status != 'unknown':
                    fail(f'{path}: status of {full}: its manifest has an answer already')
                status = answers[full]
            origin = next((o for o in about.get('overrides', []) if re.search(o['jobs'], name)), about)
            jobs.append({'family': family, 'job': name, 'status': status, 'start-here': 'yes' if full in start else 'no',
                         'args': [*(defaults.get('args') or []), *(entry.get('args') or [])],
                         'timeout': entry.get('timeout', defaults.get('timeout')),
                         'mem': entry.get('mem', defaults.get('mem')), 'input-sha256': entry['sha256'],
                         'license': origin['license'], 'source': origin['source']})
    return [j for j in jobs if re.search(only, f'{j["family"]}/{j["job"]}')]


def run_sea_vc(sea_vc, job, args):
    """The query and sea-vc's diagnostics. The input is named relative to the
    repository, so that no local path can reach the output."""
    limit = ['prlimit', f'--as={job["mem"] * 2**20}'] if job['mem'] else []
    cmd = [*limit, sea_vc, f'{job["family"]}/{job["job"]}.mlir', *args]
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=job['timeout'])
    except subprocess.TimeoutExpired:
        raise ExportError(f'not finished after {job["timeout"]} s') from None
    if p.returncode:
        lines = [x for x in p.stderr.splitlines() if 'error' in x.lower()] or p.stderr.splitlines()[-1:]
        raise ExportError(f'sea-vc exit status {p.returncode}: {" / ".join(lines)[:500]}')
    return p.stdout, p.stderr


def export(sea_vc, version, out, extra, job):
    """Writes the file of one job; its line of the index."""
    mlir = ROOT / job['family'] / f'{job["job"]}.mlir'
    if hashlib.sha256(mlir.read_bytes()).hexdigest() != job['input-sha256']:
        raise ExportError('the .mlir file is not the one of the manifest (sha256)')
    for logic in LOGICS:
        args = [*job['args'], *extra, '--smt2', DIALECT, f'--z3-logic={logic}']
        text, log = run_sea_vc(sea_vc, job, args)
        if LOGIC_MISMATCH not in log:
            break
    set_logic = f'(set-logic {logic})\n'
    head, found, body = text.partition(set_logic)
    if not found or not body.endswith('(check-sat)\n') or re.search(r'^[^;\n]', head, re.M):
        raise ExportError('unexpected output of sea-vc --smt2')
    shown = shlex.join(args)
    info = ['(set-info :smt-lib-version 2.6)', set_logic.rstrip(),
            f'(set-info :source |\nsea-mlir-bench {job["family"]}/{job["job"]}\nProject: {job["source"]}\n'
            f'Generator: {version}\nArguments: {shown}\n|)',
            f'(set-info :license "{job["license"]}")', '(set-info :category "industrial")',
            f'(set-info :status {job["status"]})']
    data = (head + '\n'.join(info) + '\n' + body).encode()
    name = f'{job["family"]}/{job["job"]}.smt2'
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {**job, 'file': name, 'logic': logic, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
            'nonstandard': ','.join(re.findall(r'^; sea\.smt2-nonportable ([^:\s]+)', head, re.M)) or '-',
            'sea-mlir': version, 'arguments': shown}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sea-vc', required=True, help='the sea-vc binary')
    ap.add_argument('--out', required=True, type=Path, help='output directory; must be empty or new')
    ap.add_argument('--jobs', type=Path, default=Path(__file__).with_name('smt2-jobs.yaml'),
                    help='job list (default: smt2-jobs.yaml next to this script)')
    ap.add_argument('--only', default='', metavar='REGEX', help='only the jobs whose <family>/<job> matches')
    ap.add_argument('-j', type=int, default=2, metavar='N', help='sea-vc processes at a time (default 2)')
    ap.add_argument('--extra-arg', action='append', default=[], metavar='ARG',
                    help="sea-vc argument added after each job's own (repeatable)")
    a = ap.parse_args()
    sea_vc = str(Path(a.sea_vc).resolve())
    version = tool_version(sea_vc)
    jobs = load_jobs(a.jobs, a.only)
    if not jobs:
        fail('no job selected')
    if a.out.exists() and any(a.out.iterdir()):
        fail(f'{a.out} is not empty')
    a.out.mkdir(parents=True, exist_ok=True)

    def one(job):
        try:
            return export(sea_vc, version, a.out, a.extra_arg, job)
        except (ExportError, OSError) as e:
            print(f'FAILED {job["family"]}/{job["job"]}: {e}', file=sys.stderr, flush=True)
            return None

    with ThreadPoolExecutor(a.j) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    lines = ['\t'.join(COLUMNS)] + ['\t'.join(str(r[c]) for c in COLUMNS) for r in rows]
    (a.out / 'index.tsv').write_text('\n'.join(lines) + '\n')
    print(f'{len(rows)} of {len(jobs)} jobs exported, {sum(r["bytes"] for r in rows)} bytes')
    return 0 if len(rows) == len(jobs) else 1


if __name__ == '__main__':
    sys.exit(main())
