"""Export only the zero-purchase plans. No simulator dependency in the OK-WW task."""
import argparse
import json

import tempo
from engine import HERE, MATCHES, RANKS, CORES, build_names
from wwduel.wardrobe import BUILD_LIMIT

OUTPUT = HERE.parent / 'ok_tasks' / 'wwduel' / 'routes.json'
SCENARIOS = ('fast', 'five', 'clear', 'all')


def export():
    data = json.loads((HERE / 'progression.json').read_text('utf8'))
    presets = {}
    for name in SCENARIOS:
        rows = tempo.route(data, name)
        badges, shop = tempo.check_route(rows,initial_dice=7)
        if any(len(r['kit'][2])!=RANKS[r['k']-1]['slots'] for r in rows):
            raise ValueError(f'unfilled gear in {name}')
        if shop or len(set(tempo.kit(r) for r in rows if tempo.kit(r)[0] != 1)) > BUILD_LIMIT:
            raise ValueError(f'unsupported purchases or capacity in {name}')
        presets[name] = [r['key'] for r in rows]
    # A short, already-cleared simple challenge if a player previously
    # received both rewards from hard, but the cumulative wins are short.
    fillers = {'full':next(r['key'] for r in tempo.route(data,'fast') if r['i']==4)}
    keys = {k for path in presets.values() for k in path} | set(fillers.values())
    steps = {}
    for key in sorted(keys):
        row = data['rows'][str(key)]
        i = row['i']
        level = 7 if i == 63 else row['k']
        build = build_names(row['kit'], RANKS[level - 1]['cap'])
        steps[str(key)] = dict(i=i, level=level, build=build, policy=row['policy'],
                               tune=row['tune'], lower=min(v[0] for v in row['means']),
                               seconds=round(row['seconds'],3), cut=row.get('cut'))
    out = dict(version=data['version'], targets=[{k:m[k] for k in ('id','name','mode','star','rewards')}
               for m in MATCHES], ranks=RANKS, emblems=CORES, plans=presets, fills=fillers, steps=steps)
    return json.dumps(out, ensure_ascii=False, separators=(',',':')) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='同步零兑换路线数据')
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    body = export()
    if args.check:
        if OUTPUT.read_text('utf8') != body:
            raise SystemExit('策略数据不同步，请重新运行 export_routes.py')
        print('自动推进与离线数据一致')
    else:
        OUTPUT.write_text(body,encoding='utf8',newline='\n')
