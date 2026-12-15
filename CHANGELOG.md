# Changelog

## 0.8.0 — 2026-12-15

Silicon Canvas can now guide an agent from the initial design description through image generation, visual review and revision.

### Drawing and review

- Give shared resources, return paths and repeated units distinct layouts. Keep matching positions aligned across phases and memory boundaries.
- Check the generated image against the design, including connection endpoints, matrix dimensions, sampled values and transition conditions.
- Recheck missing review evidence on the same image. For visible errors, choose between a local edit and regeneration and keep the strongest technically correct attempt.
- Share the same concise generation prompt across MCP, the Web workbench and the exported drawing bundle.

### Installation and Web

- Install the Codex plugin with a bundled skill and a pinned MCP backend. Standalone MCP clients can use the Windows portable archive or the Python package.
- Browse 32 examples in two synchronized rows, including 11 new figures. The viewer loads full-resolution images on demand.
- Keep the Web distribution limited to the files the site uses. Include the Codex plugin and WebP thumbnails in the source archive.

Image generation and visual interpretation require a capable host. Check labels and connections before publishing a technical figure.

## 0.7.0 — 2026-10-19

First public release of Silicon Canvas.

### Create figures with your agent

- Local STDIO MCP workflow: prepare a request, let the host model organize the source specification, and compile an Image Gen brief.
- Engineering diagrams, algorithm dataflow, state/control and timing views, spatial system illustrations, and commercial product renders.
- Shared Python core for the MCP server and the browser demonstration.
- Source-backed prompts, reference roles, captions, export bundles and image review tasks.
- English artwork by default, with natural-language descriptions in Chinese or English.

### Web demonstration

- A focused workspace with automatic visual choices and optional customization previews.
- Browser-direct DeepSeek or compatible model connection; API keys stay in page memory.
- Sixteen selected works in a continuous carousel, and a matching Agent setup guide.
- GitHub Pages deployment at <https://du-du-wang.github.io/silicon-canvas/>.

### Distribution

- Python wheel and source distribution, Windows portable MCP, and a self-contained static Web archive.
- MIT code license, bundled font notices, portable dependency licenses and release checksums.
- Public source history starts with reviewed synthetic fixtures; private development archives are not part of this release.

Image generation requires an image tool provided by the host or a separate platform. Generated labels, connections and details should be reviewed before use in technical documents.
