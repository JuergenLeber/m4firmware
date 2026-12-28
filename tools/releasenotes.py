#!/usr/bin/env python3
"""Print one version's section of RELEASE-NOTES.md as a GitHub release body.

Links relative to the repository become absolute links to the tagged
files, because a release page has no repository path to resolve them
against. With --check DIR, the section's files table (rows of name,
size and SHA-256) must match the built files in DIR, so a release can't
carry files other than the ones its notes describe.
"""
import argparse
import hashlib
import os
import re
import sys


def section(text, version):
    m = re.search(rf'^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)', text, re.M | re.S)
    if not m:
        sys.exit(f'RELEASE-NOTES.md has no section "## {version}"')
    return m.group(1).strip() + '\n'


def absolute_links(body, repo, ref):
    base = f'https://github.com/{repo}'
    def rep(m):
        target = m.group(2)
        if re.match(r'[a-z]+:|#', target):
            return m.group(0)
        path, _, anchor = target.partition('#')
        url = f'{base}/blob/{ref}/{path}' if path else f'{base}/blob/{ref}/RELEASE-NOTES.md'
        return f'{m.group(1)}({url}{"#" + anchor if anchor else ""})'
    return re.sub(r'(\]\s*)\(([^)\s]+)\)', rep, body)


def check(body, folder):
    rows = re.findall(r'^\| `([^`]+)` \| (\d+) \| `([0-9a-f]{64})` \|', body, re.M)
    if not rows:
        sys.exit('the section has no files table to check')
    bad = 0
    for name, size, sha in rows:
        data = open(os.path.join(folder, name), 'rb').read()
        got = hashlib.sha256(data).hexdigest()
        if len(data) != int(size) or got != sha:
            print(f'{name}: built {len(data)} bytes {got}, notes say {size} {sha}', file=sys.stderr)
            bad += 1
    if bad:
        sys.exit('the built files differ from the release notes')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('version')
    ap.add_argument('--repo', required=True, help='owner/name')
    ap.add_argument('--ref', required=True, help='tag the links point to')
    ap.add_argument('--notes', default='RELEASE-NOTES.md')
    ap.add_argument('--check', metavar='DIR')
    a = ap.parse_args()
    body = section(open(a.notes, encoding='utf-8').read(), a.version)
    if a.check:
        check(body, a.check)
    sys.stdout.write(absolute_links(body, a.repo, a.ref))


if __name__ == '__main__':
    main()
