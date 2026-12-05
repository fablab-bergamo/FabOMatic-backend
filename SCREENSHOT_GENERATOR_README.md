# Screenshot Generator for FabOMatic Documentation

`screenshot_generator.py` takes the screenshots used by the user manuals (`doc/UI.md`, `doc/UI.it.md`) and by the README files. It saves them in `doc/media/`: English pages as `<name>.png`, Italian pages as `IT_<name>.png`.

## Prerequisites

1. **Activate the virtual environment** (`source venv/bin/activate`).

2. **Install Playwright:**
   ```bash
   pip install playwright
   playwright install chromium
   ```

3. **Optional: install ImageMagick.** When `mogrify` is available, the white borders of the screenshots are trimmed. Without it the script continues without trimming.

4. **Start FabOMatic** in another terminal (`python run.py`), preferably on a demonstration database: everything on screen ends up in the manuals, so do not use a database with real member names, emails or card numbers. The pages with a record number in the address (machine 1) need this record to exist.

## Usage

```bash
python screenshot_generator.py                 # English and Italian
python screenshot_generator.py --lang it       # one language only
python screenshot_generator.py --url https://localhost:23336 --email admin@fablab.org --password admin
```

For each language the script:

1. selects the language and captures the public pages (login, password reset, machines status without login)
2. logs in as administrator and captures the administration pages at 1600 px width
3. captures the machines status page at phone width (390 px)

Pages taller than 1500 px (long lists) are cut at this height. The list of pages and these sizes are at the top of the script.

## After updating the screenshots

Rebuild the PDF and Word manuals (requires pandoc and xelatex):

```bash
bash doc/build_manuals.sh
```

## Troubleshooting

- **Could not connect**: FabOMatic is not running, or `--url` is wrong.
- **Login failed**: check `--email` and `--password` against `web.default_admin_email` in `settings.toml`.
- **Skipped ... HTTP 404**: the record used by the page does not exist in the database.
- **Playwright is not installed**: see the prerequisites.
