Tests that build small blogs with the docs site's blog settings and check that drafts and posts
dated in the future, in every date form, stay out of the pages, sitemap and search index, that
the preview stays `noindex` with no sitemap, and that the settings and the Docs workflow's order
stay as they must; the Docs workflow runs them before each build and checks the live site after
each deploy (`scripts/check_blog_site.py --live`).
