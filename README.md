# TV art

A new themed set of public-domain paintings every week, for a picture-frame screen saver.

- `tools/art.py` finds paintings on Wikidata and Wikimedia Commons, drafts a week, and builds the site.
- `weeks/` holds the approved weeks. Every picture is looked at before a week is added.
- `.github/workflows/art.yml` publishes this week's and next week's sets. Each set starts at midnight on Sunday, Chicago time.
