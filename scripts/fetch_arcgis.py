#!/usr/bin/env python3
"""Page through a public ArcGIS FeatureServer layer and write it as JSON lines.
Usage: fetch_arcgis.py LAYER_URL OUT.jsonl [--fields a,b,c] [--geometry]
Each line is one feature's attributes (plus 'geometry' if --geometry)."""
import json, sys, time, urllib.parse, urllib.request

def get(url, params, tries=5):
    body = urllib.parse.urlencode(params).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(url + '/query', data=body, headers={'User-Agent': 'what-haunts-this-house/0.1 (data build)', 'Content-Type': 'application/x-www-form-urlencoded'})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.load(r)
            if 'error' in d: raise RuntimeError(d['error'])
            return d
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(2 * (i + 1))

def main():
    url, out = sys.argv[1], sys.argv[2]
    fields = '*'
    geom = '--geometry' in sys.argv
    if '--fields' in sys.argv: fields = sys.argv[sys.argv.index('--fields') + 1]
    ids = get(url, {'where': '1=1', 'returnIdsOnly': 'true', 'f': 'json'})['objectIds'] or []
    ids.sort()
    n = 0
    with open(out, 'w') as f:
        for i in range(0, len(ids), 1000):
            chunk = ids[i:i + 1000]
            d = get(url, {'objectIds': ','.join(map(str, chunk)), 'outFields': fields, 'returnGeometry': 'true' if geom else 'false', 'outSR': '4326', 'f': 'json'})
            for ft in d.get('features', []):
                row = ft['attributes']
                if geom: row['geometry'] = ft.get('geometry')
                f.write(json.dumps(row) + '\n'); n += 1
            print(f'{out}: {n}/{len(ids)}', file=sys.stderr, flush=True)
    print(json.dumps({'url': url, 'rows': n, 'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}))

if __name__ == '__main__':
    main()
