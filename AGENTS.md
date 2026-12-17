# ADAM Controller project instructions

Use [Project discipline and release qualification](docs/QUALITY.md) for the working agreement. Read the [roadmap](docs/ROADMAP.md) and the relevant [test procedures](docs/TESTING.md) before planning a change.

- For tracked project work, search existing issues first. Keep the relevant milestone and issue current. Record scope, measurable acceptance criteria, progress, blockers, commit, tests and results. Close only verified work. Follow the user's instructions about GitHub access and publication.
- Start in Demo. Prefer synthetic data and loopback. For release validation use Windows Sandbox with external networking and input redirection disabled. Leave the main installation and hardware unchanged unless requested.
- Keep source tests, packaged checks, visible interaction, device readback and acoustic results separate. Preserve failures and retests. Mark deferred checks **NOT RUN**. Never infer physical support from a simulation.
- Update documentation and the results record. Review staged files, commit identity and public evidence for private data. Use the project's existing no-reply identity when publishing on behalf of its maintainer.
- For an authorized release, follow the [release checklist](.github/ISSUE_TEMPLATE/release.md) through public artifact verification. A push to main with a subject beginning with `Release v` can publish automatically. Keep routine maintenance commits separate.
