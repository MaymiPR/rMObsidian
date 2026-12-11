# Building rMObsidian from source

How to build each part on your own machine. A release is built the same way by the Build and release workflow.

## Server

Docker builds the image; nothing else is needed.

```sh
docker build --pull -t rmobsidian:local server
docker run --rm -v "$PWD/server/tests:/app/tests:ro" --entrypoint python rmobsidian:local -m unittest discover -s /app/tests
```

The first command builds on the newest base image and the newest sources of rmapi and rmc
([`docker build`](https://docs.docker.com/reference/cli/docker/buildx/build/)); the second runs the server's tests
inside the image, against the pretend reMarkable in `server/tests`. To run your build, replace the `image:` and
`pull_policy:` lines of the server in `compose.yml` with:

```yaml
    build:
      context: <path to this repository>/server
      pull: true
    image: localhost/rmobsidian:latest
```

and start it with `docker compose up -d --build rmobsidian`.

The tests also run without Docker when the server's Python packages are installed: `python3 -m unittest discover -s
server/tests`.

## Plugin

Node 22 and npm.

```sh
cd plugin
npm ci
npx eslint --max-warnings 0 .
npm run build
```

[`npm ci`](https://docs.npmjs.com/cli/commands/npm-ci) installs exactly what the lock file names; the lint run
applies the rules of Obsidian's own plugin (zero warnings); the build type-checks and writes `main.js`. Copy
`main.js`, `manifest.json` and `styles.css` into `.obsidian/plugins/rmobsidian/` of a vault to try it.

## reMarkable

`remarkable/rmobsidian-3.29.qmd` is a text file for xovi's qt-resource-rebuilder and is not built. Copy it to the
reMarkable as `docs/INSTALL.md`, Step 7, describes.

## The local check

`bash scripts/check.sh` runs the repository checks, the lint tools, the server's tests and the plugin's lint and
build, and prints one `CHECK` line. `--image` adds the image build and the tests inside it. CONTRIBUTING.md says
when it is required.
