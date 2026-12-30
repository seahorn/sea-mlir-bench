#!/usr/bin/env python3
"""Check exported SMT-LIB files: every file parses, and no answer contradicts
the file's (set-info :status ...).

Reads DIR/index.tsv (export_smt2.py). Runs z3 on each file, and with
--bitwuzla also Bitwuzla, each for at most --timeout seconds; a file without
an answer in that time is parsed again without its (check-sat). Prints one
tab-separated line per file and a summary. Exit status 1: a parse error or a
contradiction.

  check_smt2.py DIR --z3 PATH [--bitwuzla PATH] [--timeout S] [--only REGEX] [-j N]
"""
import argparse
import csv
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def solve(solver, path, timeout):
    """(answer, seconds): sat, unsat, `-` (none in time) or an error text."""
    start = time.monotonic()
    try:
        p = subprocess.run([solver, str(path)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        p = None
    seconds = time.monotonic() - start
    out = p.stdout.strip() if p else ''
    if out in ('sat', 'unsat'):
        return out, seconds
    if p and out != 'unknown':
        return f'error: {(out + p.stderr)[:200]!r}', seconds
    query = path.read_text().removesuffix('(check-sat)\n')
    # a file argument, not stdin: Bitwuzla reads its input from a file
    p = subprocess.run([solver, '/dev/stdin'], input=query, capture_output=True, text=True)
    if p.returncode or p.stdout.strip() or p.stderr.strip():
        return f'error: {(p.stdout + p.stderr)[:200]!r}', seconds
    return '-', seconds


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dir', type=Path)
    ap.add_argument('--z3', required=True)
    ap.add_argument('--bitwuzla')
    ap.add_argument('--timeout', type=float, default=30, metavar='S', help='seconds per file and solver (default 30)')
    ap.add_argument('--only', default='', metavar='REGEX', help='only the files whose name matches')
    ap.add_argument('-j', type=int, default=2, metavar='N', help='solver processes at a time (default 2)')
    a = ap.parse_args()
    solvers = {'z3': a.z3} | ({'bitwuzla': a.bitwuzla} if a.bitwuzla else {})
    with open(a.dir / 'index.tsv', newline='') as f:
        rows = [r for r in csv.DictReader(f, delimiter='\t') if re.search(a.only, r['file'])]
    if not rows:
        ap.error('no file selected')

    def one(row):
        return [solve(s, a.dir / row['file'], a.timeout) for s in solvers.values()]

    count = {n: {'confirmed': 0, 'answered-unknown': 0, 'no-answer': 0, 'contradicted': 0, 'error': 0} for n in solvers}
    print('\t'.join(['file', 'status', *(f'{n}{c}' for n in solvers for c in ('', '-seconds'))]))
    with ThreadPoolExecutor(a.j) as pool:
        for row, results in zip(rows, pool.map(one, rows)):
            status = row['status']
            for name, (answer, _) in zip(solvers, results):
                kind = ('error' if answer.startswith('error') else 'no-answer' if answer == '-' else
                        'answered-unknown' if status == 'unknown' else
                        'confirmed' if answer == status else 'contradicted')
                count[name][kind] += 1
            print('\t'.join([row['file'], status, *(x for ans, s in results for x in (ans, f'{s:.1f}'))]), flush=True)
    for name, c in count.items():
        print(f'{name}: {len(rows)} files, ' + ', '.join(f'{k} {v}' for k, v in c.items()))
    return 1 if any(c['error'] or c['contradicted'] for c in count.values()) else 0


if __name__ == '__main__':
    sys.exit(main())
