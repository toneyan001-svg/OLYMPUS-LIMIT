# Contributing to OLYMPUS LIMIT

You can help by checking a translation, documenting an unclear step or reproducing a problem with sample data. English, Armenian and Russian are welcome.

**Security or privacy concern?** [Report it privately](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/security/advisories/new). Read [SECURITY.md](SECURITY.md) first. GitHub issues, pull requests and their attachments are public.

## Choose a starting point

- [Report a bug](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/issues/new?template=bug.yml) with the version, expected result and smallest repeatable example.
- [Suggest a feature](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/issues/new?template=feature.yml) and explain what task it would simplify.
- [Check the roadmap](ROADMAP.md) and [existing issues](https://github.com/toneyan001-svg/OLYMPUS-LIMIT/issues) before starting a substantial change.
- For a translation, name the screen and language, quote the current wording and propose a replacement.

Use a disposable local directory with invented files. Never test a new protection or restore rule on your actual documents. Keep the restore destination empty and separate.

## Check the browser demo

Open `docs/index.html` directly. With Node installed, run `npm ci --prefix tests --ignore-scripts`, then `node tests/node_modules/playwright/cli.js install chromium webkit`. Run `node tests/demo.mjs` for Chromium or `node tests/demo.mjs --webkit` for Chromium and WebKit. The checks use local files, sample text, three languages and four viewport widths. A Python or Windows build is unnecessary for these tests.

## Prepare a change

1. Fork the repository and create a topic branch from the latest `main`.
2. Keep one user-visible change per pull request. Include a regression test for a bug where practical.
3. Use fake filenames. Check how cancellation, an unavailable folder and an existing destination affect the original files.
4. Check the affected text in English, Armenian and Russian. Keep screenshots free of personal information.
5. Run the relevant checks below. List the commands and results in your pull request, including checks you could not run.

## Local checks

Use a disposable Windows x64 environment. From the checkout root in PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
node --check static/app.js
```

See [TESTS.md](TESTS.md) for test coverage. Use an isolated Windows profile for tests that change file permissions or startup settings. Keep all examples and backups synthetic.

## Before submitting

Read the [code of conduct](CODE_OF_CONDUCT.md) and the [project license](LICENSE). Submit only work you have the right to share under MPL 2.0. Preserve existing attribution, document new dependencies and exclude credentials, private data, local build directories and signing material. Maintainers review changes before inclusion.
