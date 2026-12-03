"""Summarize a BG3Chronicle log session for the journal.
Usage: python3 -I chronicle_events.py <session folder with part-*.jsonl> [out.json]
Prints a per-combat and per-session summary (kills, damage dealt/taken, downs, deaths,
resurrections, spells, approval changes, level-ups, gold) with wall-clock times, so events
can be lined up with the Craig recording."""
import sys, os, json, glob, collections, datetime


def load(folder):
    ev = []
    for p in sorted(glob.glob(os.path.join(folder, 'part-*.jsonl'))):
        for line in open(p, encoding='utf-8'):
            line = line.strip()
            if line:
                try:
                    ev.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    ev.sort(key=lambda e: e.get('n', 0))
    return ev


def nm(w):
    return (w or {}).get('name') or ((w or {}).get('id') or '?')[:8]


def hhmm(e):
    t = e.get('t')
    return datetime.datetime.fromtimestamp(t).strftime('%H:%M:%S') if t else e.get('clock')


def summarize(ev):
    combats, cur = [], None
    tot = dict(kills=collections.Counter(), dealt=collections.Counter(), taken=collections.Counter(),
               downed=collections.Counter(), died=collections.Counter(), resurrected=collections.Counter(),
               spells=collections.Counter(), approval=[], levels=[], gold=collections.Counter(), items=[],
               quests=[], levels_visited=[], misses=collections.Counter())
    for e in ev:
        k = e.get('k')
        if k == 'combat_start':
            cur = dict(start=hhmm(e), end=None, rounds=0, kills=[], dealt=collections.Counter(),
                       taken=collections.Counter(), downed=[], spells=collections.Counter(), biggest=None)
            combats.append(cur)
        elif k == 'combat_end' and cur:
            cur['end'] = hhmm(e)
            cur = None
        elif k == 'round' and cur:
            cur['rounds'] = max(cur['rounds'], e.get('round') or 0)
        elif k == 'hit':
            by, tg, d = e.get('by'), e.get('target'), e.get('dmg') or 0
            if (by or {}).get('party'):
                tot['dealt'][nm(by)] += d
                if cur is not None:
                    cur['dealt'][nm(by)] += d
                    if not cur['biggest'] or d > cur['biggest'][2]:
                        cur['biggest'] = (nm(by), nm(tg), d, e.get('type'))
            if (tg or {}).get('party'):
                tot['taken'][nm(tg)] += d
                if cur is not None:
                    cur['taken'][nm(tg)] += d
        elif k == 'miss':
            if (e.get('by') or {}).get('party'):
                tot['misses'][nm(e.get('by'))] += 1
                if cur is not None:
                    cur.setdefault('misses', collections.Counter())[nm(e.get('by'))] += 1
        elif k == 'kill':
            tot['kills'][nm(e.get('by'))] += 1
            if cur is not None:
                cur['kills'].append((hhmm(e), nm(e.get('by')), nm(e.get('target'))))
        elif k in ('downed', 'died', 'resurrected'):
            w = e.get('who')
            if (w or {}).get('party') or k == 'resurrected':
                tot[k][nm(w)] += 1
                if cur is not None and k == 'downed':
                    cur['downed'].append((hhmm(e), nm(w)))
        elif k in ('spell', 'cast'):
            if (e.get('by') or {}).get('party') and k == 'spell':
                tot['spells'][(nm(e['by']), e.get('spell'))] += 1
                if cur is not None:
                    cur['spells'][(nm(e['by']), e.get('spell'))] += 1
        elif k == 'approval':
            tot['approval'].append((hhmm(e), nm(e.get('companion')), nm(e.get('toward')), e.get('value')))
        elif k == 'level_up':
            tot['levels'].append((hhmm(e), nm(e.get('who'))))
        elif k == 'gold':
            tot['gold'][nm(e.get('who'))] += e.get('delta') or 0
        elif k == 'item':
            tot['items'].append((hhmm(e), nm(e.get('who')), e.get('item')))
        elif k == 'quest':
            q = (e.get('quest'), e.get('step'))
            if not tot['quests'] or tot['quests'][-1][1:] != q:
                tot['quests'].append((hhmm(e),) + q)
        elif k == 'level':
            tot['levels_visited'].append((hhmm(e), e.get('level')))
    for c in combats:
        for key in ('dealt', 'taken', 'misses'):
            c[key] = dict(c.get(key, collections.Counter()).most_common())
        c['spells'] = [dict(by=a, spell=s, n=n) for (a, s), n in c['spells'].most_common()]
    out = {k: (dict(v.most_common()) if isinstance(v, collections.Counter) and k != 'spells' else v)
           for k, v in tot.items()}
    out['spells'] = [dict(by=a, spell=s, n=n) for (a, s), n in tot['spells'].most_common()]
    out['combats'] = combats
    out['events'] = len(ev)
    if ev:
        out['from'], out['to'] = hhmm(ev[0]), hhmm(ev[-1])
    return out


if __name__ == '__main__':
    s = summarize(load(sys.argv[1]))
    txt = json.dumps(s, indent=1, ensure_ascii=False)
    if len(sys.argv) > 2:
        open(sys.argv[2], 'w', encoding='utf-8').write(txt)
    print(txt)
