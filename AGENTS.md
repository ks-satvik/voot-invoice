# VOOT contributor guide

- Keep organization scoping in every data query.
- Never log document contents, passwords, tokens, or storage credentials.
- Long-running extraction belongs in `worker/`, never an API request.
- Fixture extraction is demo behavior and must always be labeled as such.
- Run backend tests and Ruff plus frontend test/build before committing.
- Update `docs/BUILD_LOG.md` only with results actually observed.

