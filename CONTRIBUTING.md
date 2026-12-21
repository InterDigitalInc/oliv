# Contributing to OLiV

We welcome documentation improvements, bug fixes and tests. Compatibility
and performance improvements are also welcome when they preserve the output
for the same inputs and settings.

## Video licenses and availability

We welcome pull requests to correct outdated or inaccurate license information
or to propose removing a video whose license appears incompatible with its
use in OLiV. You can open a pull request without filing an issue first.

Please include the YouTube ID and URL from the
[source manifest](manifest/source_videos_description.csv), the date you
checked and the exact license label or notice you saw. Link to any existing
issue and explain why you're proposing the change.

If a video is unavailable or you'd prefer to report a licensing concern
without submitting a patch, please follow the
[reporting instructions](SECURITY.md#unavailable-videos-and-license-changes).

## When to open an issue first

For new features or other changes to the [manifests](manifest/), sampling,
preprocessing or smOLiV frame selection, please
[open an issue](https://github.com/InterDigitalInc/oliv/issues) before
starting work. Researchers need to be able to recreate the same clips from
a given release. The maintainers will review any changes that affect the
generated clips and decide whether they warrant a new dataset version.

Adding new videos or alternative datasets is outside the current scope.

For security vulnerabilities, please use the
[private reporting process](SECURITY.md#security-vulnerabilities).

## Submitting a pull request

1. Fork the repository and create a branch from `main`.
2. Keep the change focused. For a bug fix, include a test that reproduces
   the problem. Update the documentation if the change affects how people
   use the tools.
3. For code changes, start at the repository root and run the tests with
   Python 3.10 or later and [uv](https://docs.astral.sh/uv/).

   ```bash
   cd src
   uv run python -m unittest discover -s tests -v
   ```

4. Open a pull request against `main`. Describe the change, link any related
   issue and summarize your test results. If the change affects generated
   clips, include the affected clip IDs and explain how the outputs differ.
   Please leave source videos and generated clips out of the pull request.

Only maintainers merge pull requests. Before merging, all checks must pass,
review conversations must be resolved and at least one
[code owner](.github/CODEOWNERS) other than the author must approve the change.

By submitting a contribution, you agree to make it available under the
[project license](LICENSE.txt).
