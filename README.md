# portdeveloper.github.io

Personal site. Plain HTML/CSS, no framework.

## Authoring articles

Source of truth lives in `articles-src/<slug>.md` (YAML frontmatter + markdown body).

### New article workflow

1. Drop assets into `assets/articles/<slug>/`.
2. Create `articles-src/<slug>.md`. Copy an existing one for the frontmatter shape.
3. Build:

   ```
   python3 build.py
   ```

   This regenerates `articles/<slug>.html`, `feed.xml`, and `sitemap.xml`.
4. Add the article to the Writing list in `index.html`.
5. Commit and push.

### Cross-posting

- **Dev.to (automatic)** — pushing any new or edited `articles-src/<slug>.md` to `main` triggers `.github/workflows/crosspost-devto.yml`, which waits for GitHub Pages, runs `publish_devto.py --publish` using the `DEVTO_API_KEY` repo secret, and commits the returned `devto_id` back to frontmatter (`[skip ci]`).

  You can also run it locally:

  ```
  export DEVTO_API_KEY=...          # https://dev.to/settings/extensions
  python3 publish_devto.py articles-src/<slug>.md          # creates a draft
  python3 publish_devto.py articles-src/<slug>.md --publish  # publishes/updates
  ```

  Dev.to tags must be alphanumeric. `publish_devto.py` normalizes `tags` automatically (`"Claude skills"` → `"claudeskills"`) and skips `.svg` cover images. Override with `devto_tags: [...]` in frontmatter if needed.

- **Medium (on-demand)** — Medium deprecated its public write API, so `publish_medium.py` drives your signed-in Chrome window through `https://medium.com/p/import` (which sets `rel="canonical"` automatically) via `agent-desktop`:

  ```
  python3 publish_medium.py --dry-run                      # list articles missing on Medium
  python3 publish_medium.py                                # import & publish all missing
  python3 publish_medium.py articles-src/<slug>.md         # import & publish one article
  ```

## Local preview

```
python3 -m http.server 3001
```
