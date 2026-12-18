# ADAM Controller project instructions

Use [Project discipline and release qualification](docs/QUALITY.md) for the working agreement. Read the [roadmap](docs/ROADMAP.md) and the relevant [test procedures](docs/TESTING.md) before planning a change.

- For tracked project work, search existing issues first. Keep the relevant milestone and issue current. Record scope, measurable acceptance criteria, progress, blockers, commit, tests and results. Close only verified work. Follow the user's instructions about GitHub access and publication.
- Start in Demo. Prefer synthetic data and loopback. For release validation use Windows Sandbox with external networking and input redirection disabled. Leave the main installation and hardware unchanged unless requested.
- Keep source tests, packaged checks, visible interaction, device readback and acoustic results separate. Preserve failures and retests. Mark deferred checks **NOT RUN**. Never infer physical support from a simulation.
- Update documentation and the results record. Review staged files, commit identity and public evidence for private data. Use the project's existing no-reply identity when publishing on behalf of its maintainer.
- For an authorized release, follow the [release checklist](.github/ISSUE_TEMPLATE/release.md) through public artifact verification. A push to main with a subject beginning with `Release v` can publish automatically. Keep routine maintenance commits separate.

## Working branch and verification

Before editing, read [the engineering agreement](docs/development-practices.md),
[CONTRIBUTING.md](CONTRIBUTING.md) and the specific guide for the code being
changed. Check for local instructions in the affected directory.

- Preserve user edits and data. Branch from the current `main` for new work. Reuse
  the requested PR and keep unrelated changes out.
- Once focused checks pass, checkpoint authorized repository work in a draft PR.
  Report branch, PR, head SHA and checks. Keep local-only or review-only work
  within the requested scope.
- Prove the failure case and recovery. Run focused tests and lint locally, follow
  CI for the current revision and distinguish blocked, skipped and verified
  results.
- Update documentation with behavior changes. Merge, publish, tag, bump versions,
  close issues or change repository settings only when authorized by the current
  request.
