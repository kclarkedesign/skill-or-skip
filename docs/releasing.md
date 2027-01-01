# Releasing Skill or Skip

The version comes from the git tag, so a release needs no version-bump pull request.

1. Merge the pull requests that should go out. Check that the checks are green on `main`.
2. On GitHub: **Releases, Draft a new release**.
3. **Choose a tag:** type the next version with a `v` (`v0.1.0`), choose *Create new tag on publish*, target `main`.
4. **Generate release notes.** GitHub lists the merged pull requests, grouped by the labels added automatically from the files each one changed (Tester, Videos and results, Docs, Maintenance). Write a sentence or two at the top saying what the release is for, and which video used it.
5. **Publish release.** The *Publish to PyPI* workflow builds that version, checks it matches the tag, tries it, and publishes it.

Version numbers: the last number for fixes and small additions (0.1.0 to 0.1.1), the middle one for a notable new capability (0.1 to 0.2).

If a release was created from the wrong commit, delete the release and its tag (Code, Tags), then create it again. A tag that never reached PyPI can be reused. A version that did reach PyPI can't be, even after deleting it.

## One-time setup on PyPI

PyPI trusts the workflow directly, so no password or token is stored anywhere. Before the first release, on PyPI: **Your account, Publishing, Add a new pending publisher**, GitHub tab:

| Field | Value |
|---|---|
| PyPI project name | `skill-or-skip` |
| Owner | `kclarkedesign` |
| Repository name | `skill-or-skip` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

This doesn't reserve the name. The first release does.
