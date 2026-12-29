"""World maps of the peer countries qBittorrent recorded.

Reads the two CSVs written by qBittorrent's peer-country logging and draws a
map of each, in a page of its own:

1. countries.csv -> countries-world-map.html: a two-color choropleth, red (1)
   for a country seen at least once, grey (0) for the rest.
2. country_peer_counts.csv -> country-peer-counts-map.html: the number of
   peers downloaded from in each country, on a log scale. Each IP-country pair
   counts once ever: the file also lists the hashed IPs counted, which this
   script ignores.

Every country is plotted on both maps, so hovering works either way.
"""
import csv
from datetime import datetime
import math
import os

import plotly.graph_objects as go
import plotly.io as pio
import pycountry
import webcolors

CSV_FILE = 'countries.csv'
COUNTS_FILE = 'country_peer_counts.csv'
SEEN_HTML_FILE = 'countries-world-map.html'
COUNTS_HTML_FILE = 'country-peer-counts-map.html'

# The hashes field of a country with many peers is longer than the csv
# module's default limit of 128 KiB. (sys.maxsize overflows it on Windows.)
csv.field_size_limit(2**31 - 1)

def color(x):
    # https://www.quackit.com/css/css_color_codes.cfm
    r, g, b = webcolors.name_to_rgb(x)
    return f'rgb({r}, {g}, {b})'

PRESENT_COLOR = color('red')
ABSENT_COLOR = color('lightgrey')
BORDER_COLOR = 'rgb(0, 0, 0)'

# Single-hue sequential ramp for the counts map, light to dark: plotly's Reds
# without its two lightest steps, which are too close to the grey of a country
# with no peers.
COUNT_RAMP = ['rgb(252,187,161)', 'rgb(252,146,114)', 'rgb(251,106,74)',
              'rgb(239,59,44)', 'rgb(203,24,29)', 'rgb(165,15,21)',
              'rgb(103,0,13)']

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

OUTLINES_GEOJSON = dict(type='FeatureCollection', features=[
    dict(type='Feature', id=alpha_3,
         geometry=dict(type='MultiPolygon',
                       coordinates=[[ring] for ring in polygons]))
    for alpha_3, polygons in OUTLINES.items()])


def every_country():
    """Returns [(alpha_3, name)] for every country that is plotted."""
    return ([(c.alpha_3, c.name) for c in pycountry.countries]
            + list(EXTRA_COUNTRIES.values()))


def read_csv(path):
    """Yields (alpha_3, name, row) for each recognized row of a country CSV."""
    modified = datetime.fromtimestamp(os.path.getmtime(path))
    print(f'{path} last modified {modified:%Y-%m-%d %H:%M:%S}')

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
            yield alpha_3, (csv_name if csv_name not in ('', 'N/A') else name), row

    if unknown:
        print(f'Skipped unrecognized code(s) in {path}: '
              f'{", ".join(sorted(set(unknown)))}')


def load_countries(path=CSV_FILE):
    """Returns [(alpha_3, name, seen)] for every country, CSV ones marked seen."""
    if not os.path.isfile(path):
        raise SystemExit(f'{path} not found. Run qBittorrent with country '
                         f'recording enabled first.')

    found = {alpha_3: name for alpha_3, name, _ in read_csv(path)}

    every = every_country()
    total = len(every)
    print(f'{len(found)} of {total} countries seen '
          f'({100 * len(found) / total:.2f}%).')

    return sorted((alpha_3, found.get(alpha_3, name), int(alpha_3 in found))
                  for alpha_3, name in every)


def load_counts(path=COUNTS_FILE):
    """Returns [(alpha_3, name, count)] for every country, 0 if not in the CSV."""
    found = {}
    if os.path.isfile(path):
        for alpha_3, name, row in read_csv(path):
            try:
                count = int((row.get('count') or '').strip())
            except ValueError:
                continue
            if count > 0:
                found[alpha_3] = (name, count)
    else:
        print(f'{path} not found: the peer count map will be empty until '
              f'qBittorrent has recorded some peers.')

    total = sum(count for _, count in found.values())
    print(f'{total} peers counted in {len(found)} countries.')
    top = sorted(found.values(), key=lambda nc: -nc[1])[:10]
    for name, count in top:
        print(f'  {count:>8}  {name}')

    return sorted((alpha_3, *found.get(alpha_3, (name, 0)))
                  for alpha_3, name in every_country())


def traces(countries, geo, **style):
    """Returns (plotly-shape traces, outline traces) for [(alpha_3, name, z)].

    The outline traces must be drawn after the others, so that Kosovo covers
    the part of Serbia plotly draws in its place.
    """
    groups = ([c for c in countries if c[0] not in OUTLINES],
              [c for c in countries if c[0] in OUTLINES])
    result = ([], [])
    for i, group in enumerate(groups):
        if not group:
            continue
        codes, names, z = map(list, zip(*group))
        result[i].append(dict(
            type='choropleth',
            geo=geo,
            locations=codes,
            z=z,
            text=names,
            marker=dict(line=dict(color=BORDER_COLOR, width=1)),
            **(dict(geojson=OUTLINES_GEOJSON) if i else {}),
            **style,
        ))
    return result


def flat(fill):
    """Style that draws every country in one fill, whatever its z."""
    return dict(colorscale=[[0.0, fill], [1.0, fill]], autocolorscale=False,
                showscale=False)


def seen_traces(countries, geo):
    """Traces for the seen / not seen map of [(alpha_3, name, seen)]."""
    return traces(
        countries, geo,
        hovertemplate='%{text}<br>%{z}<extra></extra>',
        # Repeating the color at the midpoint makes plotly draw two flat
        # classes instead of a 0-to-1 gradient.
        colorscale=[[0.0, ABSENT_COLOR], [0.5, ABSENT_COLOR],
                    [0.5, PRESENT_COLOR], [1.0, PRESENT_COLOR]],
        zmin=0,
        zmax=1,
        autocolorscale=False,
        showscale=False,
    )


def count_traces(countries, geo):
    """Traces for the peer count map of [(alpha_3, name, count)].

    Counts are colored by log10 through the shared 'coloraxis', since a few
    countries have far more peers than the rest; countries with no peers are
    drawn grey by traces of their own, as log10(0) has no color.
    """
    absent = [c for c in countries if c[2] == 0]
    present = [(a, n, math.log10(c), c) for a, n, c in countries if c > 0]

    zero_base, zero_outlines = traces(
        absent, geo, hovertemplate='%{text}<br>0 peers<extra></extra>',
        **flat(ABSENT_COLOR))

    # customdata carries the real count for the hover, z only its log.
    base, outlines = [], []
    for group, out in (([p for p in present if p[0] not in OUTLINES], base),
                       ([p for p in present if p[0] in OUTLINES], outlines)):
        if not group:
            continue
        b, o = traces([p[:3] for p in group], geo, coloraxis='coloraxis',
                      customdata=[p[3] for p in group],
                      hovertemplate='%{text}<br>%{customdata:,} peers'
                                    '<extra></extra>')
        out.extend(b + o)

    return zero_base + base, zero_outlines + outlines


def count_coloraxis(countries):
    """The shared log-scale color axis for the peer count map."""
    largest = max((c for _, _, c in countries), default=1)
    decades = max(1, math.ceil(math.log10(max(largest, 1))))
    tickvals = list(range(decades + 1))
    return dict(
        colorscale=[[i / (len(COUNT_RAMP) - 1), c]
                    for i, c in enumerate(COUNT_RAMP)],
        cmin=0,
        cmax=max(math.log10(largest), 1) if largest > 0 else 1,
        colorbar=dict(
            title='Peers',
            tickvals=tickvals,
            ticktext=[f'{10 ** v:,}' for v in tickvals],
        ),
    )


def write_map(base, outlines, title, path, **layout):
    """Writes one choropleth to an HTML file and opens it."""
    # Plotly's own shapes first, then the outlines on top of them.
    fig = go.Figure(data=base + outlines)

    # The land underneath only shows through for the few codes plotly's ISO-3
    # map doesn't know, so it is drawn in the same grey as an unseen country.
    fig.update_geos(
        showframe=False,
        showcoastlines=False,
        showland=True,
        landcolor=ABSENT_COLOR,
        showcountries=True,
        countrycolor=BORDER_COLOR,
        lonaxis=dict(range=[-180, 180]),
        lataxis=dict(range=[-60, 85]),
        projection=dict(type='mercator', rotation=dict(lon=0)),
    )

    # No fixed height, so that the map fills the browser window.
    fig.update_layout(title=dict(text=title, x=0.5), **layout)

    pio.write_html(fig, file=path, auto_open=True)
    print(f'Wrote {path}')


def create_seen_map(seen, path=SEEN_HTML_FILE):
    """Writes the seen / not seen choropleth to an HTML file."""
    seen_total = sum(s for _, _, s in seen)
    write_map(*seen_traces(seen, 'geo'),
              f'Peer Countries ({seen_total} seen)', path)


def create_count_map(counts, path=COUNTS_HTML_FILE):
    """Writes the peer count choropleth to an HTML file."""
    peers_total = sum(c for _, _, c in counts)
    write_map(*count_traces(counts, 'geo'),
              f'Peers per Country ({peers_total:,} peers)', path,
              coloraxis=count_coloraxis(counts))


if __name__ == '__main__':
    create_seen_map(load_countries())
    create_count_map(load_counts())
