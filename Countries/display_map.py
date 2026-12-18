"""World map: the peer countries recorded in countries.csv, present or not.

Reads the CSV written by qBittorrent's peer-country logging and draws a
two-color choropleth: red (1) for a country seen at least once, grey (0) for
the rest. Every country is plotted, so hovering works either way.
"""
import csv
from datetime import datetime
import os

import plotly.graph_objects as go
import plotly.io as pio
import pycountry
import webcolors

CSV_FILE = 'countries.csv'
HTML_FILE = 'countries-world-map.html'

def color(x):
    # https://www.quackit.com/css/css_color_codes.cfm
    r, g, b = webcolors.name_to_rgb(x)
    return f'rgb({r}, {g}, {b})'

PRESENT_COLOR = color('red')
ABSENT_COLOR = color('lightgrey')
BORDER_COLOR = 'rgb(0, 0, 0)'

# Codes the GeoIP database uses that are not in ISO 3166-1, so pycountry lacks
# them, mapped to (user-assigned alpha-3 code, name).
EXTRA_COUNTRIES = {
    'XK': ('XKX', 'Kosovo'),
}

# Countries drawn from these outlines, on top of plotly's map, instead of from
# plotly's own shapes, by alpha-3 code: a list of polygons, each a clockwise
# ring of [lon, lat] rounded to 3 decimals.
OUTLINES = {
    # Plotly's map has no Kosovo: it draws it as part of Serbia. From Natural
    # Earth 1:110m admin-0 countries (public domain).
    'XKX': [[
        [20.59, 41.855], [20.523, 42.218], [20.284, 42.32], [20.071, 42.589],
        [20.258, 42.813], [20.497, 42.885], [20.635, 43.217], [20.814, 43.272],
        [20.957, 43.131], [21.143, 43.069], [21.274, 42.91], [21.439, 42.863],
        [21.633, 42.677], [21.775, 42.683], [21.663, 42.439], [21.543, 42.32],
        [21.577, 42.245], [21.353, 42.207], [20.762, 42.052], [20.717, 41.847],
        [20.59, 41.855]]],
    # Plotly's map has two shapes with this code, but colors only the first
    # (Gaza) and leaves the West Bank grey. Both copied from plotly's map.
    'PSE': [[
        [34.269, 31.221], [34.219, 31.323], [34.492, 31.595],
        [34.269, 31.221]], [
        [35.476, 31.493], [35.233, 31.376], [34.935, 31.345], [35.012, 31.662],
        [35.222, 31.8], [34.986, 31.968], [34.991, 32.21], [35.09, 32.475],
        [35.232, 32.543], [35.555, 32.389], [35.522, 31.715],
        [35.476, 31.493]]],
}


def load_countries(path=CSV_FILE):
    """Returns [(alpha_3, name, seen)] for every country, CSV ones marked seen."""
    if not os.path.isfile(path):
        raise SystemExit(f'{path} not found. Run qBittorrent with country '
                         f'recording enabled first.')

    modified = datetime.fromtimestamp(os.path.getmtime(path))
    print(f'{path} last modified {modified:%Y-%m-%d %H:%M:%S}')

    found = {}
    unknown = []
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            code = (row.get('code') or '').strip().upper()
            if not code:
                continue

            if code in EXTRA_COUNTRIES:
                alpha_3, name = EXTRA_COUNTRIES[code]
            else:
                country = pycountry.countries.get(alpha_2=code)
                if country is None:
                    unknown.append(code)
                    continue
                alpha_3, name = country.alpha_3, country.name

            # The CSV name is what qBittorrent displayed; prefer it in hovers,
            # unless qBittorrent had no name for the code either.
            csv_name = (row.get('name') or '').strip()
            found[alpha_3] = csv_name if csv_name not in ('', 'N/A') else name

    if unknown:
        print(f'Skipped unrecognized code(s): {", ".join(sorted(set(unknown)))}')

    # Every country is plotted, not just the ones seen, so that the unseen ones
    # get a hover label and a 0 of their own.
    every = ([(c.alpha_3, c.name) for c in pycountry.countries]
             + list(EXTRA_COUNTRIES.values()))

    total = len(every)
    print(f'{len(found)} of {total} countries seen '
          f'({100 * len(found) / total:.2f}%).')

    countries = [(alpha_3, found.get(alpha_3, name), alpha_3 in found)
                 for alpha_3, name in every]
    return sorted(countries)


def choropleth(countries, **kwargs):
    """Returns one choropleth trace for [(alpha_3, name, seen)]."""
    codes, names, seen = map(list, zip(*countries))
    return dict(
        type='choropleth',
        locations=codes,
        z=[int(s) for s in seen],
        text=names,
        hovertemplate='%{text}<br>%{z}<extra></extra>',
        # Repeating the color at the midpoint makes plotly draw two flat
        # classes instead of a 0-to-1 gradient.
        colorscale=[[0.0, ABSENT_COLOR], [0.5, ABSENT_COLOR],
                    [0.5, PRESENT_COLOR], [1.0, PRESENT_COLOR]],
        zmin=0,
        zmax=1,
        autocolorscale=False,
        showscale=False,
        marker=dict(
            line=dict(
                color=BORDER_COLOR,
                width=1
            )),
        **kwargs,
    )


def create_map(countries, path=HTML_FILE):
    """Writes the choropleth to an HTML file."""
    # Plotly's own shapes first, then the outlines on top of them, so that
    # Kosovo covers the part of Serbia plotly draws in its place.
    outlines = dict(type='FeatureCollection', features=[
        dict(type='Feature', id=alpha_3,
             geometry=dict(type='MultiPolygon',
                           coordinates=[[ring] for ring in polygons]))
        for alpha_3, polygons in OUTLINES.items()])
    data = [choropleth([c for c in countries if c[0] not in OUTLINES]),
            choropleth([c for c in countries if c[0] in OUTLINES],
                       geojson=outlines)]
    seen = sum(s for _, _, s in countries)

    # The land underneath only shows through for the few codes plotly's ISO-3
    # map doesn't know, so it is drawn in the same grey as an unseen country.
    layout = dict(
        title=f'Peer Countries ({seen} seen)',
        geo=dict(
            showframe=False,
            showcoastlines=False,
            showland=True,
            landcolor=ABSENT_COLOR,
            showcountries=True,
            countrycolor=BORDER_COLOR,
            lonaxis=dict(range=[-180, 180]),
            lataxis=dict(range=[-60, 85]),
            projection=dict(
                type='mercator',
                rotation=dict(lon=0)
            )
        )
    )

    fig = go.Figure(data=data, layout=layout)
    pio.write_html(fig, file=path, auto_open=True)
    print(f'Wrote {path}')


if __name__ == '__main__':
    create_map(load_countries())
