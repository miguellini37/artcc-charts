# Maintaining the site by hand

This is for anyone who changes the code directly. It says where things are, how to try a
change, and what to be careful with. The [README](README.md) covers building, publishing and
releases. Examples use ZDV.

## How it fits together

There is no server and no database. A Python script turns FAA files into a folder of web pages, and
the pages do the rest in the visitor's browser.

```
FAA files  ->  fetch.py  ->  parse.py  ->  checks.py  ->  render.py  ->  site/
               download      sort by       stop if it     fill in the    ZDV.html
               to cache/     center        looks wrong    templates      data/ZDV.js ...
```

| Folder or file | Holds | Language |
| --- | --- | --- |
| `artcc_charts/config.py` | Settings: centers, chart types, limits | Python |
| `artcc_charts/*.py` | The build. `__main__.py` runs the steps in order | Python |
| `artcc_charts/templates/` | The fixed parts of each page | HTML with Jinja |
| `artcc_charts/static/style.css` | All colors, sizes and layout | CSS |
| `artcc_charts/static/app.js` | Everything that happens on a center's page | JavaScript |
| `artcc_charts/static/shared.js` | Search, storage and airport codes | JavaScript |
| `artcc_charts/static/index.js`, `preferences.js` | The first page and the Preferences page | JavaScript |
| `tests/` | Tests of the Python code | Python |
| `.github/` | Publishing, testing and failure reports on GitHub | YAML and shell |

The larger files start with a list of their contents.

## Try a change

1. Start from `dev`: `git checkout dev && git pull && git checkout -b my-change`
2. Edit the files.
3. Run `python -m unittest`.
4. Build one center: `python -m artcc_charts --centers ZDV --force`. The first build of a
   cycle downloads about 10 MB from the FAA.
5. Open `site/index.html` in a browser. Build and reload after each edit. With one center you see
   the ZDV version of the site. Leave out `--centers ZDV` to see the full one.
6. Commit, and open a pull request against `dev`.

The tests do not cover the browser code. After changing JavaScript, HTML or CSS, click through a page
yourself: open an airport and a chart, pin it, search, and reload. Press F12 and look
at the Console tab, where a JavaScript error shows its file and line.

## Common changes

| To change | Edit |
| --- | --- |
| A color | `static/style.css`, under "Color schemes". Check Blue, Dark and Light |
| A size or spacing | `static/style.css`. Change the first number in `calc(...)`, and check all three text sizes |
| Text on the About page | `templates/about.html` |
| Text on the first page | `templates/index.html`, and `static/index.js` for "Your centers" and similar headings |
| The name of a chart type, or their order | `CHART_TYPES` in `config.py` |
| Which center an airport is under | `overrides.csv` |
| Add a site for one center | `SINGLE_CENTER_SITES` in `config.py` |
| How long a short-term pin lasts | `SHORT_PIN_MS` in `static/app.js`, and the texts that say "12 hours" there |
| How many recent charts show | `RECENT_SHOWN` in `static/app.js` |
| How many recent ECHO airports show | `ECHO_SHOWN` in `static/app.js` |
| Which approaches show first at busy airports | `DEFAULT_APPROACH_KINDS` and `MANY_APPROACHES` in `static/app.js` |
| How approaches are sorted into kinds | `APPROACH_KINDS` in `static/app.js` |
| Add a preference | Follow the steps at the top of `static/preferences.js` |
| Add a color scheme | `static/style.css` and `templates/preferences.html` |
| The flyer | `static/flyer.webp` and `templates/flyer-image.html` |
| When the site checks for a new cycle | `schedule` in `.github/workflows/publish.yml` |

Paths that start with `static/` or `templates/` are inside `artcc_charts/`, as is `config.py`.
The flyer picture also shows some of these numbers, such as the 12 hours and the eight recent charts.

## Be careful with

- **Anything saved in visitors' browsers.** Renaming a `localStorage` key, or changing what it holds,
  loses people's pins and preferences. The README lists them all. The codes in `CHART_TYPES`, `CENTERS`
  and `APPROACH_KINDS` are saved too.
- **Names used in two places.** The `id` and `data-` names in the templates are looked up in the
  JavaScript, and class names in the CSS. Search the whole project before you rename one.
- **The data files.** `render.py` writes lists that the JavaScript reads by position, such as
  `[type, name, PDF]`. Change both sides together.
- **Failed checks.** When a build says `FAILED checks`, the site that is up stays as it is. Find out
  what changed in the FAA's data before you loosen a limit in `config.py`.

## If a build fails

On GitHub, a failed run opens an issue named "The site update failed" with a link to its log
(see `.github/report-update.sh`). The log shows one of these messages.

| Message | Usual meaning |
| --- | --- |
| `could not download ...` | The FAA's server is down, or a cycle's files are not posted yet. Try later |
| `asked for cycle ... but the FAA index is cycle ...` | The FAA's files do not match the date yet. The later runs of the day try again |
| `... no longer has columns: ...` | The FAA renamed a column in its airport files. Update the names in `parse.py` |
| `... airports have no center` | Often a new FAA code. Add it to `CENTER_FOR_OTHER_FAA_CODE` in `config.py` |
| `chart does not open: ...` | The FAA's server is slow, or it moved its PDFs. If it lasts, check `CHART_BASE` in `config.py` |
| `holds files that this script did not write` | `--out` points at a folder with other files. Choose a new or empty one |
| `Note: unknown FAA chart type ...` | Not a failure. Add the code to the right line of `CHART_TYPES` |

## Words used in the code

| Word | Meaning |
| --- | --- |
| Center | An ARTCC, by its code, such as ZDV |
| Cycle | The FAA's 28-day chart period. 2612 is the 12th of 2026 |
| Ident | The FAA identifier of an airport, such as DEN. The ICAO code is KDEN |
| ECHO | Airports without a control tower or Class B, C or D airspace |
| `iap`, `star`, `dp` | Approach, arrival and departure charts |
| `apd`, `min`, `lah`, `hot`, `dau` | Airport diagram, minimums, LAHSO, hot spots, other |
| Metafile | The FAA's list of every chart |
| NASR | The FAA's airport and airspace data |
| Override | An airport we put under a different center than the FAA does |
| Carried | In an offline copy, a chart kept from an earlier cycle because it did not change |
| Template | A page with gaps, which `render.py` fills in |
