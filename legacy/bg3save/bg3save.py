"""Extract campaign state from a BG3 save folder/zip into state.json + a markdown report.
Usage: python3 -I bg3save.py <save.lsv> <outdir> [--prev previous_state.json] [--loca English.pak] [--lookup lookup_dir]
Pure Python + system libzstd/liblz4 via ctypes. Uses lspk.py and lsf.py from the same folder."""
import sys, os, json, re, collections, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lspk, lsf

PLAYERS = {'Barbarian': 'nabarb', 'Sorcerer': 'Calcalaida', 'Bard': 'Condorello'}
REGION = {'CHA': 'Cappella / Nautiloide', 'CRA': 'Nautiloide (crash)', 'TUT': 'Nautiloide (tutorial)',
          'DEN': 'Boschetto dei druidi', 'GOB': 'Accampamento goblin', 'UND': 'Underdark',
          'CRE': 'Creche Y\'llek / Rosymorn', 'CAMP': 'Accampamento', 'ORI': 'Compagni (Origin)',
          'GLO': 'Globali', 'FOR': 'Foresta / Crollo', 'HAG': 'Megera (Auntie Ethel)',
          'PLA': 'Passo di montagna / Pianure', 'WLD': 'Mondo Atto 1', 'SCL': 'Atto 2 (Ombre)',
          'MOO': 'Atto 2 (Moonrise)', 'LOW': 'Atto 3 (Città bassa)', 'BGO': 'Atto 3 (Rivington)',
          'CTY': 'Atto 3', 'WYR': 'Atto 3 (Wyrm)', 'END': 'Finale', 'BHVR': 'Comportamenti',
          'SHA': 'Atto 2 (Shar)', 'ARC': 'Arcane Tower', 'CHAP': 'Cappella', 'TWN': 'Atto 2',
          'HAV': 'Atto 2 (Last Light)', 'COL': 'Colonia', 'IRN': 'Atto 3 (Fonderia)'}
NOTABLE = re.compile(r'^(MAG_|UNI_|UND_|CRE_|DEN_|GOB_|HAG_|SCL_|PLA_|FOR_|WPN_|ARM_|Quest_|GLO_SoulCoin|DLC_)')
JUNK = re.compile(r'(Underwear|Camp_|Torch|Bedroll|Keychain|Pouch|Backpack|Bag_|_Pack$)')
SKILLS = ['Deception', 'Intimidation', 'Performance', 'Persuasion', 'Acrobatics', 'SleightOfHand', 'Stealth',
          'Arcana', 'History', 'Investigation', 'Nature', 'Religion', 'Athletics', 'AnimalHandling', 'Insight',
          'Medicine', 'Perception', 'Survival', 'check']  # 18 = raw ability check
ABIL = ['None', 'STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA']
# character GUID prefix -> (name, player); CustomIconImg in dialog lines carries it
CHARS = {'7c237c1b': ('Nab', 'nabarb'), '1ac052fd': ('Annie', 'Calcalaida'), '932480d0': ('Condorello', 'Condorello'),
         'd61d12ad': ('Varanna Sunblossom (mercenaria)', 'nabarb'), '58a69333': ("Lae'zel", 'compagna'),
         '3ed74f06': ('Shadowheart', 'compagna'), '2c76687d': ('Karlach', 'compagna'), 'ad9af97d': ('Gale', 'compagno'),
         'c7c13742': ('Astarion', 'compagno'), 'c774d764': ('Wyll', 'compagno')}


def child(n, name):
    for c in n.get('children', []):
        if c['name'] == name:
            return c


def top(tree, name):
    return [r for r in tree if r['name'] == name][0]


def load_lookup(d):
    out = {}
    if d:
        for k in ('quests', 'flags', 'stats_names', 'characters', 'templates', 'classes', 'waypoints'):
            p = os.path.join(d, k + '.json')
            if os.path.exists(p):
                out[k] = json.load(open(p))
    return out


def extract(lsv, outdir, loca_path=None, lookup_dir=None):
    LK = load_lookup(lookup_dir)
    os.makedirs(outdir, exist_ok=True)
    raw = os.path.join(outdir, 'raw')
    lspk.extract(lsv, raw)
    si = json.load(open(os.path.join(raw, 'SaveInfo.json')))
    meta = lsf.read_lsf(os.path.join(raw, 'meta.lsf'))[0]['children'][0]
    G = lsf.read_lsf(os.path.join(raw, 'Globals.lsf'))
    story = open(os.path.join(raw, 'StorySave.bin'), 'rb').read()
    sx = bytes(b ^ 0xAD for b in story)
    names = {}
    for m in re.finditer(rb'([A-Za-z0-9_]+?)_([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', sx):
        names[m.group(2).decode()] = m.group(1).decode()

    st = {}
    ma = meta['attrs']
    st['save_time'] = datetime.datetime.fromtimestamp(ma['SaveTime'], datetime.timezone.utc).astimezone(
        datetime.timezone(datetime.timedelta(hours=1))).strftime('%Y-%m-%d %H:%M')
    st['level'] = si.get('Current Level')
    st['game_version'] = si.get('Game Version')
    st['difficulty'] = si.get('Difficulty')
    st['leader'] = ma.get('LeaderName')
    st['mods'] = [m['attrs']['Name'] for m in meta['children'][0]['children'][0]['children']
                  if m['attrs']['Name'] not in ('GustavX', 'Gustav', 'GustavDev')]
    st['game_time_s'] = top(G, 'Journal')['attrs']['CurrentGameTime']
    party = []
    for c in si['Active Party']['Characters']:
        cl = c['Classes'][0]
        party.append(dict(name={'Barbarian': 'Nab', 'Sorcerer': 'Annie', 'Bard': 'Condorello', 'Fighter': "Lae'zel"}.get(cl['Main']), cls=cl['Main'], sub=cl.get('Sub'), race=c['Race'], origin=c['Origin'],
                          level=c['Level'], xp=c['Experience Points (Total)'],
                          player=PLAYERS.get(cl['Main'], 'Calcalaida (compagno)' if c['Origin'] != 'Generic' else '?'),
                          pos=[round(v, 2) for v in c['Position']]))
    st['party'] = party

    # quests
    J = top(G, 'Journal')
    cats = {q['attrs']['QuestID']: q['attrs']['CategoryID'] for q in child(J, 'QuestCategories').get('children', [])}
    quests = {}
    for qp in child(child(J, 'Quests'), 'Quests').get('children', []):
        qid = qp['attrs']['MapKey']
        q = qp['children'][0]['children'][0]
        steps = [s['attrs']['QuestUnlockedSteps'] for s in q.get('children', []) if s['name'] == 'QuestUnlockedSteps']
        quests[qid] = dict(category=cats.get(qid, ''), objective=q['attrs'].get('ObjectiveID'), steps=steps,
                           disabled=q['attrs'].get('QuestDisabled'))
    st['quests'] = quests

    # dialog log
    L = {}
    if loca_path:
        import loca
        L = loca.load(loca_path)
    dlog, dtext = [], []
    for d in child(J, 'DialogLogs').get('children', []):
        a = d['attrs']
        rolls, lines = [], []
        lines_node = child(d, 'DialogLogLines')
        prev = ''
        for ln in (lines_node.get('children', []) if lines_node else []):
            la = ln['attrs']
            sh = la['DLogLine_SpeakerName']['handle']
            who = CHARS.get(la.get('CustomIconImg', '')[:8], (None,))[0] or L.get(sh) or sh
            text = L.get(la['DLogLine_Text']['handle'], '')
            if la.get('RollAbility', 0):
                sk = la['RollSkill']
                rolls.append(dict(who=who, skill=SKILLS[sk] if sk < len(SKILLS) else sk,
                                  ability=ABIL[la['RollAbility']] if la['RollAbility'] < len(ABIL) else la['RollAbility'],
                                  success=la['RollIsSuccess'], passive=la['RollIsPassive']))
                if L: rolls[-1]['after_line'] = prev[:120]
            elif text:
                lines.append(dict(who=who, text=text))
                prev = text
        entry = dict(file=a.get('DLOG_FileName', '').replace('.lsj', ''), day=a.get('DLOG_GameDay'),
                     t=a.get('DLOG_Timestamp'), rolls=rolls)
        if L:
            entry['speaker'] = L.get(a['DLOG_SpeakerName']['handle'], '')
            entry['place'] = L.get(a['DLOG_LevelName']['handle'], '')
            dtext.append(dict(entry, lines=lines))
            entry = dict(entry, rolls=[{k: v for k, v in r.items() if k != 'after_line'} for r in rolls])
        dlog.append(entry)
    if dtext:
        # game text stays local: used to write notes, not archived verbatim
        dtext.sort(key=lambda x: (x['t'] or 0))
        json.dump(dtext, open(os.path.join(outdir, 'dialogs_text.json'), 'w'), indent=1, ensure_ascii=False)
    dlog.sort(key=lambda x: (x['t'] or 0))
    st['dialogs'] = dlog
    st['game_day'] = max((d['day'] or 0) for d in dlog) if dlog else None

    st['waypoints'] = sorted(w['attrs']['WaypointName'] for w in
                             child(top(G, 'RegisteredWaypoints'), 'RegisteredWaypoints').get('children', []))

    # global flags
    vm = child(top(G, 'OsirisVariableHelper'), 'VariableManager')
    fm = child(child(vm, 'FlagMap'), 'FlagContainerMap').get('children', [])
    flags_true, flags_false, unresolved = [], [], 0
    for o in fm:
        g = o['attrs']['MapKey']
        v = o['children'][0]['attrs']['Flags']
        n = names.get(g) or (LK.get('flags', {}).get(g) or {}).get('name')
        if not n:
            unresolved += 1
            n = g
        (flags_true if v else flags_false).append(n)
    st['flags_true'] = sorted(flags_true)
    st['flags_false'] = sorted(flags_false)
    st['flags_unresolved'] = unresolved

    # inventories by position match
    items = child(child(top(G, 'Items'), 'ItemFactory'), 'Items').get('children', [])
    inv = collections.defaultdict(list)
    for it in items:
        a = it['attrs']
        p = [round(v, 2) for v in a['Translate']]
        for m in party:
            if p == m['pos'] and a.get('Stats'):
                inv[m['cls']].append(a['Stats'])
    st['inventory'] = {k: sorted(v) for k, v in inv.items()}

    # ECS world (NewAge): sheets, approval, deaths, calendar
    import ecs
    try:
        st['ecs'] = ecs.World(bytes.fromhex(top(G, 'NewAge')['attrs']['NewAge'])).decode(LK)
    except Exception as ex:  # layout may change with patches
        st['ecs'] = dict(error=repr(ex))

    # names from the lookup tables (short labels only; long game text goes to state_text.json)
    if LK:
        sn = LK.get('stats_names', {})
        st['inventory_names'] = {k: sorted(sn.get(x, x) for x in v) for k, v in st['inventory'].items()}
        qt, text = {}, {}
        for qid, q in st['quests'].items():
            lq = LK.get('quests', {}).get(qid, {})
            qt[qid] = lq.get('title')
            text[qid] = dict(title=lq.get('title'), steps=[dict(id=s_, **(lq.get('steps', {}).get(s_) or {}))
                                                           for s_ in q['steps']])
        st['quest_titles'] = qt
        json.dump(text, open(os.path.join(outdir, 'state_text.json'), 'w'), indent=1, ensure_ascii=False)
    json.dump(st, open(os.path.join(outdir, 'state.json'), 'w'), indent=1, ensure_ascii=False)
    return st


def diff(prev, cur):
    out = {}
    pt, ct = set(prev.get('flags_true', [])), set(cur.get('flags_true', []))
    out['flags_new'] = sorted(ct - pt)
    out['flags_cleared'] = sorted(pt - ct)
    out['quests_new'] = sorted(set(cur['quests']) - set(prev['quests']))
    out['quest_steps_new'] = {q: [s for s in v['steps'] if s not in prev['quests'].get(q, {}).get('steps', [])]
                              for q, v in cur['quests'].items()}
    out['quest_steps_new'] = {k: v for k, v in out['quest_steps_new'].items() if v}
    out['quests_completed'] = sorted(q for q, v in cur['quests'].items() if v['category'] == 'CompletedQuests'
                                     and prev['quests'].get(q, {}).get('category') != 'CompletedQuests')
    out['waypoints_new'] = sorted(set(cur['waypoints']) - set(prev['waypoints']))
    out['items_new'] = {}
    for k, v in cur['inventory'].items():
        c = collections.Counter(v) - collections.Counter(prev['inventory'].get(k, []))
        out['items_new'][k] = sorted(c.elements())
    return out


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('lsv'); ap.add_argument('outdir')
    ap.add_argument('--prev', help='previous state.json for diff')
    ap.add_argument('--loca', help='English.pak (or .loca) to resolve dialog text')
    ap.add_argument('--lookup', help='lookup tables folder built by build_lookup.py')
    ar = ap.parse_args()
    st = extract(ar.lsv, ar.outdir, ar.loca, ar.lookup)
    if ar.prev:
        d = diff(json.load(open(ar.prev)), st)
        json.dump(d, open(os.path.join(sys.argv[2], 'diff.json'), 'w'), indent=1, ensure_ascii=False)
    print(json.dumps({k: st[k] for k in ['save_time', 'level', 'game_day', 'game_time_s', 'leader']}, ensure_ascii=False))
