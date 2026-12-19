# Building rmObsidian from source

How to build each part on your own machine. A release is built the same way by the Build and release workflow.
The server is [rmfakecloud-rs](https://github.com/MaymiPR/rmfakecloud-rs) and is built from its own repository.

## Plugin

Node 22 and npm.

```sh
cd plugin
npm ci
npx eslint --max-warnings 0 .
npm test
npm run build
```

[`npm ci`](https://docs.npmjs.com/cli/commands/npm-ci) installs exactly what the lock file names; the lint run
applies the rules of Obsidian's own plugin (zero warnings); [`npm test`](https://docs.npmjs.com/cli/commands/npm-test)
runs the tests in `src/` with [Node's test runner](https://nodejs.org/api/test.html); the build type-checks and
writes `main.js`. Copy
`main.js`, `manifest.json` and `styles.css` into `.obsidian/plugins/rmobsidian/` of a vault to try it.

## reMarkable

`remarkable/rmobsidian-3.29.qmd` is a text file for xovi's qt-resource-rebuilder and is not built. Copy it to the
reMarkable as `docs/INSTALL.md`, Step 3, describes. `python3 scripts/check_qmd.py remarkable/rmobsidian-3.29.qmd`
reads it the way xovi's loader does and reports what would make the reMarkable drop the file.

## The local check

`bash scripts/check.sh` runs the repository checks, the check of the reMarkable file, the lint tools and the
plugin's lint, build, tests and audit, and prints one `CHECK` line. CONTRIBUTING.md says when it is required.
