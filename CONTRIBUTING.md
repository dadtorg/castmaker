# Contributing

Castmaker is a local studio with a Python engine and API, a React interface, and renderer preparation tools.

- `engine/` owns generation planning, validation, jobs and renderer integration.
- `packages/` owns theme data, prompts, recipes and locale resources.
- `server/` owns the local HTTP boundary and persistent application state.
- `installer/` owns installation state and runtime preparation.
- `farm/` owns worker coordination and provider lifecycle adapters.
- `web/` owns the user interface; it consumes server contracts.
- `tests/` contains isolated behavioral and boundary tests.
- `docs/` contains the User Guide and Architecture reference, authored as Markdown and built into the local documentation site.

Issues and pull requests here cover Castmaker and its RPG theme. Adult content is off-topic in this repository, and an issue or pull request about it is closed. Questions about adult themes go to [r/castmaker18](https://www.reddit.com/r/castmaker18/), which is for adults only. General questions and your pictures go to [r/castmaker](https://www.reddit.com/r/castmaker/).

Keep changes within the owning layer. Theme data must not execute shell commands or change engine code. Treat configuration, credentials and generated work as application data outside the source checkout. Never place credentials in fixtures or issue reports.

Use Python 3.11 or newer and Node 22.18 or newer. Install development dependencies with `python -m pip install -e '.[dev]'`, and frontend dependencies with `npm --prefix web ci`. Run `python -m pytest`, `npm --prefix web test`, and `npm --prefix web run build`. Tests use temporary application data and provider doubles; paid infrastructure and generation require a separately selected live test.

A change should explain the user-visible behavior, its owning layer, its validation, and any compatibility or data migration effects. Preserve user libraries across upgrades. Add tests for boundary changes and recovery behavior rather than duplicating implementation details.

Keep documentation links relative to real Markdown files so the source remains readable on GitHub. Use neutral, isolated examples for screenshots and verify that documentation builds and links still work. Update the User Guide for changed interface behavior and the Architecture reference for changed contracts.

Before preparing a public distribution, follow `docs/public-release.md`. Licensing and redistribution rights for each model asset must be established separately from source-code licensing.

Contributions are accepted under the [contributor agreement](CONTRIBUTOR-AGREEMENT.md), which lets the project keep offering commercial licenses for the whole of the software. A pull request records agreement by including the line the agreement quotes.
