"""Builds the ARTCC Charts site from FAA data.

What each file does, in the order a build uses them:

    __main__.py   The command itself. Reads the options, then runs the steps below
    config.py     Settings: centers, chart types, FAA addresses, limits. Start here for most changes
    cycle.py      Works out the FAA's 28-day cycle dates
    fetch.py      Downloads the FAA's files into cache/
    parse.py      Reads those files, and sorts airports and charts into centers
    checks.py     Refuses to publish data that looks wrong
    offline.py    Saves the chart PDFs too, only with --offline
    render.py     Writes the site, from templates/ and static/

MAINTAINING.md lists common changes and where to make them. BUILDING.md covers running a build.
"""
