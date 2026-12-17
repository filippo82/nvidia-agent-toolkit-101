# Build and maintain the guides

Read the Markdown directly in the repository or use the searchable
[Zensical](https://zensical.org/docs/get-started/) site. Both come from the
same files. A GitHub Pages deployment is unnecessary for local use.

## Preview before installing Docker

Start in the checkout. The first sync downloads Python and locked dependencies.
The default development group includes Zensical. A runtime-only installation
with `--no-dev` omits the builder.

```sh
uv sync --locked
uv run agent-stack docs
```

Visit [127.0.0.1:8091](http://127.0.0.1:8091/), click Search, type “tunnel”
and choose the remote guide. Use the menu on a phone or the sidebar on a
larger screen. Use the theme button for light or dark mode. Copy a command
block with its copy button. Stop the server with Ctrl+C. For a different port
run `uv run agent-stack docs --port 9091`. Restart after edits to rebuild.

## Serve alongside reports

`uv run agent-stack web` and `uv run agent-stack up --web` build the same
guides before starting the viewer. Open [the dashboard](http://127.0.0.1:8090/)
and choose **Documentation** or visit [the guides](http://127.0.0.1:8090/docs/).
**Evaluation dashboard** returns to the root on the same port, including
[forwarded connections](remote.md#open-the-private-viewer). The standalone
preview only serves documentation. The integrated viewer requires Docker and a
configuration file. A running viewer sees a successful rebuild after refresh.

## Edit, build and verify

1. Update the relevant page in `docs/`. Use plain Markdown, relative links and
   unique headings. Include command location, expected outcome and next action.
   Keep command examples in fenced `sh` blocks. Never include private values.
2. Register each new page in [navigation](../zensical.toml) and the
   [reader index](index.md). Register intentional images, scripts and styles
   in the asset list in [the builder](../src/agent_stack/documentation.py).
   Keep assets local to avoid external requests.
3. Run these commands. Browser checks require Chrome or Chromium. Pass
   `--browser /path/to/chromium` to the last command for a custom installation.

```sh
uv run python scripts/check_docs.py
uv run agent-stack docs --build-only
uv run python scripts/check_site.py
```

The builder stages only registered pages and assets, converts source links
outside the docs directory into GitHub links and runs a clean strict build.
A failed build leaves the previous site in place. The generated folder
`web/docs/` is ignored by Git. Never edit the generated HTML.

To refresh the numbered dashboard screenshots after a UI change, run
`uv run python scripts/check_site.py --capture-sample`. It uses a temporary
viewer containing only the bundled sample. Inspect both images, then rebuild
and test. Never substitute a private run for the sample.

## Future static hosting

To prepare a release, use a clean checkout, run the checks above and review
the complete output including the search index. For a future GitHub Pages
workflow the artifact root would be **only the contents of `web/docs/`**.
Preserve relative URLs when deploying under a project path. Verify the search
and nested pages there. Do not publish `web/`, deployment state or evaluation
reports. Publication and enabling Pages are separate administrative decisions.
