"""Connectivity probe only; does not modify any source data."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

URL = 'https://api.vworld.kr/ned/data/getEBOfficeInfo'

def main():
    key = os.environ.get('VWORLD_API_KEY','').strip()
    if not key:
        raise SystemExit('VWORLD_API_KEY is missing')
    params = {'ldCode':'41','format':'json','numOfRows':'10','pageNo':'1',
              'key':key,'domain':'https://apt-sunho.onrender.com'}
    url = URL + '?' + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as e:
        raise SystemExit(f'VWorld HTTP {e.code}') from None
    except (OSError, ValueError) as e:
        raise SystemExit(f'VWorld connection failure: {type(e).__name__}') from None
    body = next((payload[name] for name in ('EDOffices','EBOffices','response')
                 if isinstance(payload.get(name), dict)), {})
    fields = body.get('field') or []
    if isinstance(fields, dict):
        fields = [fields]
    total = int(body.get('totalCount') or 0)
    if total <= 0 or not isinstance(fields, list) or not fields:
        raise SystemExit('VWorld no usable records returned')
    print(f'PASS: totalCount={total}, returned={len(fields)}')
    print('Latest source date in sample:', max(str(r.get('lastUpdtDt','')) for r in fields))

if __name__ == '__main__':
    main()
