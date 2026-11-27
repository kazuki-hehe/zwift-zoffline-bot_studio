import json, io
p = r'E:\Github\zwift-offline\data\game_info.txt'
with io.open(p, encoding='utf-8') as f:
    txt = f.read()
txt = txt.lstrip('\ufeff\u200b ')
j = json.loads(txt)
print(list(j.keys()))
for k, v in j.items():
    print(k, type(v), (len(v) if hasattr(v, '__len__') else ''))
maps = j.get('maps')
if maps:
    print('map0 keys', list(maps[0].keys()))
    print('map names', [(m.get('name'), m.get('id'), len(m.get('routes') or [])) for m in maps])
    r = maps[0]['routes'][0]
    print('route keys', list(r.keys()))
    for m in maps:
        for rt in (m.get('routes') or []):
            if 'crit' in str(rt.get('name','')).lower():
                print('CRIT ROUTE', m.get('name'), rt.get('name'), rt.get('id'))
