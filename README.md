# ARTCC Charts

FAA terminal charts for every ARTCC, in the style of the ZDV charts site. A Python
script downloads the FAA's data for each 28-day cycle and writes the whole site as
HTML and JavaScript files. Any web host can serve them.

## Build the site

    pip install -r requirements.txt
    python -m artcc_charts

The site is written to `site/`. Open `site/index.html`, or upload the folder to a host.

| Option | Use |
| --- | --- |
| `--centers ZOB,ZDV,ZAN` | Build only some centers |
| `--cycle next` | Build the coming cycle early, with `--out` to keep it apart |
| `--force` | Rebuild a cycle that is already built |
| `--offline` | Save the charts too. See below |
| `--out FOLDER` | Write the site somewhere else. The folder must be new, empty, or a site built earlier |

## Save an offline copy

This is optional, and does not affect the website. It saves the site and the chart PDFs of
one or more centers, to use without a network. This saves Denver (ZDV):

    python -m artcc_charts --offline

For other centers, add `--centers`, such as `--centers ZDV,ZLC`. Open `offline/index.html`
when it is done. One center is 120 to 290 MB. If the download
stops partway, run it again to carry on.

Run the same command after each new cycle. It then downloads only the charts that the FAA
marks as changed, about a tenth of them. The rest still show the dates of an earlier cycle in the
margin, and the viewer says so. To download those again too, add `--every-chart`. After a
gap of more than one cycle, it downloads everything.

## Keep it current

Run the same command once a day, soon after 0901Z, when new cycles take effect. It does
nothing, and contacts nobody, until there is a new cycle. A cycle's data is about 10 MB
and is kept in `cache/`, so a rebuild only asks the FAA whether the files changed. If a download or a check fails, it exits with an
error and leaves the existing site in place. The site then warns visitors once its
charts expire.

On GitHub, `.github/workflows/publish.yml` does all of this and publishes to GitHub
Pages. In the repository's settings, set Pages to publish from GitHub Actions.
`last-build.json` records the cycle that is online.

## Change what it shows

- `overrides.csv` moves an airport to a different center.
- `artcc_charts/config.py` lists the centers, chart types and check limits.
- `artcc_charts/templates/` and `artcc_charts/static/` hold the page layout, colors and
  browser code.

## Test

    python -m unittest

The tests use made-up data and need no network. GitHub also runs them on every pull request.
