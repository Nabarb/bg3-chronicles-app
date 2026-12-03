"""Decode the useful parts of the NewAge ECS block (LSMF) of a BG3 save.
Builds on lsmf.py. Decoded so far (layouts found by inspection, BG3 4.1.1):
  core.v0.Level                       u64 entStart, entEnd, ownerStart, ownerEnd -> entity GUID list + per-component owner maps
  game.templates.v0.TemplateComponent string view (u64 off, u32 len) -> template / global character GUID
  game.display_names.v2.Component     u64 start,end -> 64-byte TranslatedString pair; custom name at +48 (u64 off, u32 len)
  game.experience.v0.ExperienceComponent  i32 total, i32 ?, i32 ?
  game.stats.v0.HealthComponent       i32 current, i32 max, ...
  game.stats.v0.LevelComponent        i32 level
  game.stats.v3.StatsComponent        u32 ?, u32 ?, i32 STR DEX CON INT WIS CHA, i32 proficiency
  game.stats.v0.ClassesComponent      u64 start,end -> 40-byte entries: GUID class, GUID subclass, i32 level, ...
  game.approval.v0.Ratings            u64 keysStart, keysEnd(=valsStart), ?, valsEnd, guidsStart, guidsEnd
                                      keys: u64 pointers to player entity GUIDs; vals: i32 approval per player
  game.death.v4.DeathComponent        presence = dead (global entities only)
  game.calendar.v0.DaysPassedComponent i32 days; game.camp.v0.TotalSuppliesComponent i32 supplies
"""
import struct, sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lsmf

NONE = 0xffffffffffffffff


class World:
    def __init__(self, blob):
        self.m = m = lsmf.LSMF(blob)
        es, ee, os_, oe = struct.unpack('<4Q', next(m.rows('core.v0.Level')))
        self.ents = [m.guid(m.at(es + 16 * i, 16)) for i in range((ee - es) // 16)]
        self.idx = {g: i for i, g in enumerate(self.ents)}
        self.own = {}
        for i in range((oe - os_) // 32):
            s, e, ci, n = struct.unpack('<4Q', m.at(os_ + 32 * i, 32))
            if n:
                self.own[ci] = list(struct.unpack('<%dI' % n, m.at(s, 4 * n)))

    def comp(self, name):
        c = self.m.comps.get(name)
        if not c or c['index'] not in self.own:
            return {}
        return dict(zip(self.own[c['index']], self.m.rows(name)))

    def sv(self, row, pos=0):
        o, n = struct.unpack_from('<QI', row, pos)
        if o == NONE or not 0 < n < 4096:
            return None
        return self.m.at(o, n).decode('utf-8', 'replace')

    def templates(self):
        return {k: self.sv(v) for k, v in self.comp('game.templates.v0.TemplateComponent').items()}

    def names(self):
        out = {}
        for k, v in self.comp('game.display_names.v2.Component').items():
            s, e = struct.unpack_from('<QQ', v, 0)
            if s == NONE or e - s < 64:
                continue
            nm = self.sv(self.m.at(s, 64), 48)
            if nm:
                out[k] = nm
        return out

    def decode(self, lookup=None):
        L = lookup or {}
        chars, tmpls, classes = L.get('characters', {}), L.get('templates', {}), L.get('classes', {})
        tpl = self.templates()
        names = self.names()

        def who(ei):
            t = tpl.get(ei)
            x = chars.get(t) or tmpls.get(t) or {}
            return dict(entity=ei, template=t, name=names.get(ei) or x.get('name'), internal=x.get('internal'))

        xp = {k: struct.unpack_from('<i', v)[0] for k, v in self.comp('game.experience.v0.ExperienceComponent').items()}
        hp = {k: struct.unpack_from('<2i', v) for k, v in self.comp('game.stats.v0.HealthComponent').items()}
        lvl = {k: struct.unpack_from('<i', v)[0] for k, v in self.comp('game.stats.v0.LevelComponent').items()}
        stats = {k: struct.unpack_from('<6i', v, 8) for k, v in self.comp('game.stats.v3.StatsComponent').items()}
        cls = {}
        for k, v in self.comp('game.stats.v0.ClassesComponent').items():
            s, e = struct.unpack_from('<QQ', v)
            lst = []
            if s != NONE:
                for o in range(s, e, 40):
                    d = self.m.at(o, 40)
                    c, sc = self.m.guid(d[:16]), self.m.guid(d[16:32])
                    lst.append(dict(cls=(classes.get(c) or {}).get('display') or c,
                                    sub=(classes.get(sc) or {}).get('display') or (None if sc.startswith('00000000') else sc),
                                    level=struct.unpack_from('<i', d, 32)[0]))
            cls[k] = lst
        players = [k for k in self.comp('game.avatar.v0.AvatarComponent')]
        party = list(self.comp('game.party.v0.MemberComponent'))

        def sheet(ei):
            d = who(ei)
            d.update(level=lvl.get(ei), xp=xp.get(ei), hp=list(hp[ei]) if ei in hp else None,
                     abilities=dict(zip(['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'], stats[ei])) if ei in stats else None,
                     classes=cls.get(ei))
            return d

        approval = []
        for ei, row in self.comp('game.approval.v0.Ratings').items():
            p = struct.unpack('<6Q', row)
            if p[0] == NONE:
                continue
            keys = struct.unpack('<%dQ' % ((p[1] - p[0]) // 8), self.m.at(p[0], p[1] - p[0]))
            vals = struct.unpack('<%di' % ((p[3] - p[1]) // 4), self.m.at(p[1], p[3] - p[1]))
            towards = {}
            for kptr, v in zip(keys, vals):
                g = self.m.guid(self.m.at(kptr, 16))
                pe = self.idx.get(g)
                towards[(names.get(pe) if pe is not None else None) or g] = v
            approval.append(dict(companion=who(ei)['name'], internal=who(ei)['internal'], towards=towards))
        dead = [who(ei) for ei in self.comp('game.death.v4.DeathComponent')]

        def one(name, fmt='<i'):
            r = next(self.m.rows(name), None) if name in self.m.comps else None
            return struct.unpack_from(fmt, r)[0] if r else None

        return dict(
            players=[sheet(ei) for ei in players],
            party=[sheet(ei) for ei in party],
            approval=sorted(approval, key=lambda a: -sum(a['towards'].values())),
            dead_globals=[dict(name=d['name'], internal=d['internal']) for d in dead],
            days_passed=one('game.calendar.v0.DaysPassedComponent'),
            camp_supplies=one('game.camp.v0.TotalSuppliesComponent'),
        )

    def idx_of(self, g):
        return self.idx.get(g)


def load_lookup(d):
    out = {}
    for k in ('characters', 'templates', 'classes'):
        p = os.path.join(d, k + '.json')
        if os.path.exists(p):
            out[k] = json.load(open(p))
    return out


if __name__ == '__main__':
    blob = open(sys.argv[1], 'rb').read()
    lk = load_lookup(sys.argv[2]) if len(sys.argv) > 2 else {}
    print(json.dumps(World(blob).decode(lk), indent=1, ensure_ascii=False))
