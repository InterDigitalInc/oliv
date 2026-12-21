# Contributing to OLiV

## Start with an issue

Every pull request must link to an existing GitHub issue. This includes
bug fixes, documentation edits and video license corrections.

Before starting work, please
[search the issues](https://github.com/InterDigitalInc/oliv/issues).
If someone has already raised the topic, describe your proposed change in
a comment. Otherwise, open a new issue explaining what you'd like to change
and why.

For security vulnerabilities, please use the
[private reporting process](SECURITY.md#security-vulnerabilities) first.
Coordinate with the maintainers before opening a public issue or pull request.

## Video licenses and availability

We welcome pull requests to correct outdated or inaccurate license information
or to propose removing a video whose license appears incompatible with its
use in OLiV. Please follow the
[reporting instructions](SECURITY.md#unavailable-videos-and-license-changes)
when opening or updating the issue. You can also use those instructions to
report an unavailable video.

## Changes to the tools and dataset

We welcome bug fixes, tests and documentation improvements. Compatibility
and performance improvements are also welcome when they preserve the output
for the same inputs and settings.

Researchers need to be able to recreate the same clips from a given release.
For changes to the [manifests](manifest/), sampling, preprocessing or smOLiV
frame selection, please describe in the issue how the change would affect
the generated clips. The maintainers will review the impact and decide
whether a new dataset version is needed.

Adding new videos or alternative datasets is outside the current scope.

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

4. Open a pull request against `main` and link to the issue where you
   proposed the change. Summarize the change and any tests you ran. If the
   change affects generated clips, include the clip IDs and explain how
   the outputs differ. Please leave source videos and generated clips out
   of the pull request.

Only maintainers merge pull requests. Before merging, all checks must pass,
review conversations must be resolved and at least one
[code owner](.github/CODEOWNERS) other than the author must approve the change.

By submitting a contribution, you agree to make it available under the
[project license](LICENSE.txt).
