"""Write the project's version into every file that holds it, and date the CHANGELOG section.

    python scripts/bump_version.py 1.2.0 --dry     # show what would change
    python scripts/bump_version.py 1.2.0           # write, and commit "Release 1.2.0"
    python scripts/bump_version.py 1.2.0 --tag     # create the annotated tag 1.2.0 on the release commit (not pushed)
    python scripts/bump_version.py 1.2.0-rc.1 --tag   # a candidate of 1.2.0: tagged on the same commit, no file changes
    python scripts/bump_version.py --show          # print the version each file holds

A version is never edited by hand. The tag is the bare version, without a leading v (STANDARDS.md, Versions).
The commit and the tag carry the maintainer's no-reply identity. Nothing is pushed. Standard library only.
"""
import argparse, datetime, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDENTITY = ['-c', 'user.name=Maymi', '-c', 'user.email=159730528+MaymiPR@users.noreply.github.com']

# Project block: the project's id and the files that hold its version. (path, kind): kind "json" is the top-level
# "version" key (and the root package of a package-lock.json); any other kind is a regular expression whose first
# group is the version.
PROJECT_ID = 'rmobsidian'
VERSION_FILES = [
    ('server/rmobsidian_server.py', r'^VERSION = "([^"]+)"'),
    ('plugin/manifest.json', 'json'),
    ('plugin/package.json', 'json'),
    ('plugin/package-lock.json', 'json'),
]
RELEASE_FOOTER = """
**Holds:** the image `ghcr.io/maymipr/rmobsidian:{version}` (amd64 and arm64), the plugin (`main.js`,
`manifest.json`, `styles.css`) and the reMarkable file `rmobsidian-3.29.qmd`, written for reMarkable software 3.29.

**Tested on** the reMarkable Paper Pro Move only.

**Install:** follow [docs/INSTALL.md](https://github.com/MaymiPR/rMObsidian/blob/{version}/docs/INSTALL.md). Every
file is listed in `SHA256SUMS.txt`; `VERSIONS.txt` lists what the image was built from.
"""
# Project block end


def _read(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
        return fh.read()


def _version_in(path, kind):
    text = _read(path)
    if kind == 'json':
        return json.loads(text).get('version')
    m = re.search(kind, text, re.M)
    return m.group(1) if m else None


def read_versions():
    return {path: _version_in(path, kind) for path, kind in VERSION_FILES}


def _write(path, kind, version):
    text = _read(path)
    if kind == 'json':
        # Only the root "version" (and the lock file's root package) changes; the layout of the file is kept.
        old = json.loads(text)['version']
        count = 2 if path.endswith('package-lock.json') else 1
        new = text.replace(f'"version": "{old}"', f'"version": "{version}"', count)
    else:
        m = re.search(kind, text, re.M)
        new = text[:m.start(1)] + version + text[m.end(1):]
    if new != text:
        with open(os.path.join(ROOT, path), 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(new)
    return new != text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('version', nargs='?')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--tag', action='store_true')
    ap.add_argument('--show', action='store_true')
    args = ap.parse_args()
    if args.show or not args.version:
        for path, v in read_versions().items():
            print(f'{v}\t{path}')
        return 0
    if not re.fullmatch(r'\d+\.\d+\.\d+(-rc\.\d+)?', args.version):
        sys.exit('the version is x.y.z or x.y.z-rc.N')
    git = lambda *a: subprocess.run(['git', '-C', ROOT, *a], check=True)
    if args.tag:
        # a candidate (1.2.0-rc.1) is tagged on the commit that holds its version (1.2.0)
        if set(read_versions().values()) != {args.version.split('-rc.')[0]}:
            sys.exit('the files do not hold this version: run without --tag first')
        git(*IDENTITY, 'tag', '-a', args.version, '-m', args.version)
        print(f'tag {args.version} created; push it on approval: git push origin {args.version}')
        return 0
    log = _read('CHANGELOG.md')
    dated = f'## {args.version} ({datetime.date.today().isoformat()})'
    final = '-' not in args.version
    if final and '## Unreleased' not in log:
        sys.exit('CHANGELOG.md has no "## Unreleased" section')
    for path, kind in VERSION_FILES:
        print(('would write ' if args.dry else 'write ') + path)
        if not args.dry:
            _write(path, kind, args.version)
    if final:
        print(('would date ' if args.dry else 'date ') + 'CHANGELOG.md: ' + dated)
        if not args.dry:
            with open(os.path.join(ROOT, 'CHANGELOG.md'), 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(log.replace('## Unreleased', '## Unreleased\n\n' + dated, 1))
    if not args.dry:
        git('add', 'CHANGELOG.md', *[p for p, _ in VERSION_FILES])
        git(*IDENTITY, 'commit', '-m', f'Release {args.version}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
