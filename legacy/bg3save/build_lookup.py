"""Build compact lookup tables from Gustav.pak + Shared.pak + English.pak, so the big paks can be deleted.
Usage: python3 -I build_lookup.py <Game data dir with Gustav.pak, Shared.pak> <English.pak> <outdir>
Writes JSON tables to <outdir> (game text in English; keep them local, don't publish)."""
import sys, os, re, json, gc, time
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lspk, lsf, loca

T0 = time.time()


def log(*a):
    print('[%5.0fs]' % (time.time() - T0), *a, flush=True)


def handle(v):
    return v.get('handle') if isinstance(v, dict) else None


def main(gamedir, english, out, only='quests,flags,templates,chars,stats,allstats,misc'):
    want = set(only.split(',')).__contains__
    os.makedirs(out, exist_ok=True)
    L = loca.load(english)
    log('loca', len(L))
    tx = lambda h: L.get(h) if h else None
    paks = []
    for p in ('Gustav.pak', 'Shared.pak'):
        f, e = lspk.read_package(os.path.join(gamedir, p))
        paks.append((p, f, e))
        log(p, len(e))

    def entries(pat):
        rx = re.compile(pat)
        for p, f, e in paks:
            for x in e:
                if rx.search(x['name']):
                    yield p, f, x

    def dump(name, obj):
        json.dump(obj, open(os.path.join(out, name), 'w'), ensure_ascii=False, separators=(',', ':'))
        log('wrote', name, len(obj))

    # ---- quests (LSX) ----
    quests, cats, objectives = {}, {}, {}
    for p, f, x in [] if not want('quests') else entries(r'Story/Journal/(quest|questcategory|objective)_prototypes\.lsx$'):
        root = ET.fromstring(lspk.read_entry(f, x))
        def attrs(node):
            d = {}
            for a in node.findall('attribute'):
                d[a.get('id').strip()] = a.get('handle') if a.get('type') == 'TranslatedString' else a.get('value')
            return d
        kind = x['name'].rsplit('/', 1)[1].split('_')[0]
        for node in root.iter('node'):
            a = attrs(node)
            if kind == 'quest' and node.get('id') == 'Quest':
                steps = {}
                ch = node.find('children')
                for st in (ch.findall('node') if ch is not None else []):
                    sa = attrs(st)
                    steps[sa.get('ID')] = dict(text=tx(sa.get('Description')), dev=sa.get('DevComment') or None,
                                               objective=sa.get('Objective') or None)
                q = quests.setdefault(a['QuestID'], dict(steps={}))
                q.update(title=tx(a.get('QuestTitle')) or q.get('title'), category=a.get('CategoryID'),
                         parent=a.get('ParentQuestID') or None)
                q['steps'].update(steps)
            elif kind == 'questcategory' and node.get('id') == 'QuestCategory':
                cats[a.get('CategoryID') or a.get('ID')] = tx(a.get('Name') or a.get('CategoryName')) or a
            elif kind == 'objective' and node.get('id') == 'Objective':
                objectives[a.get('ObjectiveID') or a.get('ID')] = tx(a.get('Description'))
        log('quests from', p, x['name'])
    if want('quests'):
        dump('quests.json', quests)
        dump('quest_categories.json', cats)
        dump('objectives.json', {k: v for k, v in objectives.items() if v})

    # ---- flags (one LSF per flag) ----
    flags = {}
    for p, f, x in (entries(r'^Public/[^/]+/Flags/[0-9a-f-]+\.lsf$') if want('flags') else []):
        try:
            a = lsf.read_lsf(lspk.read_entry(f, x))[0]['attrs']
            flags[a['UUID']] = dict(name=a.get('Name'), desc=a.get('Description') or None, usage=a.get('Usage'))
        except Exception as ex:
            log('flag fail', x['name'], ex)
    if want('flags'):
        dump('flags.json', flags)

    # ---- root templates ----
    tmpl = {}
    for p, f, x in (entries(r'^Public/[^/]+/RootTemplates/_merged\.lsf$') if want('templates') else []):
        t = lsf.read_lsf(lspk.read_entry(f, x))
        for go in t[0].get('children', []):
            a = go.get('attrs', {})
            if a.get('Type') not in ('item', 'character'):
                continue
            tmpl[a['MapKey']] = dict(n=a.get('Name'), t=a.get('Type')[0], d=handle(a.get('DisplayName')),
                                     s=a.get('Stats') or None, p=a.get('ParentTemplateId') or a.get('TemplateName') or None,
                                     desc=handle(a.get('Description')), tech=handle(a.get('TechnicalDescription')))
        del t; gc.collect()
        log('templates', x['name'], len(tmpl))

    def resolve(k, field, depth=0):
        v = tmpl.get(k)
        if not v or depth > 10:
            return None
        h = v.get(field)
        if h and h != 'ls::TranslatedStringRepository::s_HandleUnknown' and L.get(h):
            return L[h]
        return resolve(v.get('p'), field, depth + 1)

    templates, stats_names = {}, {}
    if not want('templates') and os.path.exists(os.path.join(out, 'templates.json')):
        templates = json.load(open(os.path.join(out, 'templates.json')))
        for k, v in templates.items():
            if v.get('stats') and v.get('name'):
                stats_names.setdefault(v['stats'], v['name'])
    for k, v in tmpl.items():
        name = resolve(k, 'd')
        templates[k] = dict(name=name, internal=v['n'], type=v['t'], stats=v['s'], parent=v['p'],
                            desc=resolve(k, 'desc'))
        if v['s'] and name and v['s'] not in stats_names:
            stats_names[v['s']] = name
    if want('templates'):
        dump('templates.json', templates)

    # ---- placed characters in levels (global NPCs) ----
    chars = {}
    for p, f, x in (entries(r'^Mods/[^/]+/(Levels|Globals)/[^/]+/Characters/_merged\.lsf$') if want('chars') else []):
        lvl = x['name'].split('/')[3]
        try:
            t = lsf.read_lsf(lspk.read_entry(f, x))
        except Exception as ex:
            log('char fail', x['name'], ex); continue
        for go in t[0].get('children', []):
            a = go.get('attrs', {})
            if 'MapKey' not in a:
                continue
            name = tx(handle(a.get('DisplayName'))) or (templates.get(a.get('TemplateName')) or {}).get('name')
            chars[a['MapKey']] = dict(name=name, internal=a.get('Name'), level=lvl, template=a.get('TemplateName'),
                                      stats=a.get('Stats') or None)
        del t; gc.collect()
    if want('chars'):
        dump('characters.json', chars)

    # ---- stats .txt (items) ----
    stats = {}
    for p, f, x in (entries(r'^Public/[^/]+/Stats/Generated/Data/(Armor|Weapon|Object)\.txt$') if want('stats') else []):
        cur = None
        for line in lspk.read_entry(f, x).decode('utf-8', 'replace').splitlines():
            m = re.match(r'new entry "(.+)"', line)
            if m:
                cur = stats.setdefault(m.group(1), {}); continue
            if cur is None:
                continue
            m = re.match(r'(type|using) "(.+)"', line)
            if m:
                cur[m.group(1)] = m.group(2); continue
            m = re.match(r'data "(.+?)" "(.*)"', line)
            if m and m.group(1) in ('RootTemplate', 'Rarity', 'Unique', 'Boosts', 'PassivesOnEquip', 'Slot',
                                    'Damage', 'ArmorClass', 'Weapon Properties', 'Proficiency Group',
                                    'StatusOnEquip', 'ObjectCategory', 'Flags'):
                cur[m.group(1)] = m.group(2)
    for k, v in stats.items():
        rt = v.get('RootTemplate')
        if rt and rt in templates and templates[rt]['name']:
            v['name'] = templates[rt]['name']
            stats_names.setdefault(k, v['name'])
        elif k in stats_names:
            v['name'] = stats_names[k]
    # inherit names through 'using'
    for k, v in stats.items():
        u, depth = v.get('using'), 0
        while 'name' not in v and u and depth < 8:
            if stats.get(u, {}).get('name'):
                break
            u = stats.get(u, {}).get('using'); depth += 1
    if want('stats'):
        dump('item_stats.json', stats)
        dump('stats_names.json', stats_names)
    if want('allstats'):
        allst = {}
        for p, f, x in entries(r'^Public/[^/]+/Stats/Generated/Data/[^/]+\.txt$'):
            cur = None
            for line in lspk.read_entry(f, x).decode('utf-8', 'replace').splitlines():
                m = re.match(r'new entry "(.+)"', line)
                if m:
                    cur = allst.setdefault(m.group(1), {}); continue
                if cur is None:
                    continue
                m = re.match(r'(type|using) "(.+)"', line)
                if m:
                    cur[m.group(1)] = m.group(2); continue
                m = re.match(r'data "(DisplayName|SpellType|Level|SpellSchool)" "(.*)"', line)
                if m:
                    v = m.group(2)
                    if m.group(1) == 'DisplayName':
                        v = L.get(v.split(';')[0])
                    if v:
                        cur[m.group(1)] = v
        for k, v in allst.items():  # inherit display names
            u, d = v.get('using'), 0
            while 'DisplayName' not in v and u and d < 8:
                if allst.get(u, {}).get('DisplayName'):
                    v['DisplayName'] = allst[u]['DisplayName']
                u = allst.get(u, {}).get('using'); d += 1
        dump('stats_all.json', {k: {kk: vv for kk, vv in v.items() if kk in ('type', 'DisplayName', 'SpellType', 'Level', 'SpellSchool')}
                                for k, v in allst.items()})
    if not want('misc'):
        log('done'); return

    # ---- waypoints, origins, approval reactions ----
    wp = {}
    for p, f, x in entries(r'Localization/Waypointshrines2?\.lsf$'):
        def walk(n):
            a = n.get('attrs', {})
            for k, v in a.items():
                if isinstance(v, dict) and L.get(v.get('handle')):
                    wp[a.get('Name') or a.get('MapKey') or a.get('UUID') or k] = L[v['handle']]
            for c in n.get('children', []):
                walk(c)
        for r in lsf.read_lsf(lspk.read_entry(f, x)):
            walk(r)
    dump('waypoints.json', wp)

    origins = {}
    for p, f, x in entries(r'^Public/[^/]+/Origins/Origins\.lsx$'):
        root = ET.fromstring(lspk.read_entry(f, x))
        for node in root.iter('node'):
            if node.get('id') != 'Origin':
                continue
            a = {at.get('id'): (at.get('handle') or at.get('value')) for at in node.findall('attribute')}
            origins[a.get('UUID')] = dict(name=a.get('Name'), display=tx(a.get('DisplayName')),
                                          global_template=a.get('GlobalTemplate'), class_uuid=a.get('ClassUUID'))
    dump('origins.json', origins)

    classes = {}
    for p, f, x in entries(r'^Public/[^/]+/ClassDescriptions/ClassDescriptions\.lsx$'):
        root = ET.fromstring(lspk.read_entry(f, x))
        for node in root.iter('node'):
            if node.get('id') != 'ClassDescription':
                continue
            a = {at.get('id'): (at.get('handle') or at.get('value')) for at in node.findall('attribute')}
            classes[a.get('UUID')] = dict(name=a.get('Name'), display=tx(a.get('DisplayName')), parent=a.get('ParentGuid'))
    dump('classes.json', classes)

    react = {}
    for p, f, x in entries(r'ApprovalRatings/Reactions/[0-9a-f-]+\.lsx$'):
        root = ET.fromstring(lspk.read_entry(f, x))
        rid, deltas = None, {}
        for node in root.iter('node'):
            a = {at.get('id'): at.get('value') for at in node.findall('attribute')}
            if 'UUID' in a and rid is None:
                rid, rname = a['UUID'], a.get('Name')
            if 'id' in a and 'value' in a:
                deltas[a['id']] = int(a['value'])
        if rid:
            react[rid] = dict(name=rname, deltas=deltas)
    dump('approval_reactions.json', react)

    meta = dict(built=time.strftime('%Y-%m-%d %H:%M'),
                sources={p: dict(entries=len(e), bytes=os.path.getsize(os.path.join(gamedir, p))) for p, f, e in paks})
    dump('_meta.json', meta)
    log('done')


if __name__ == '__main__':
    main(*sys.argv[1:5])
