"""The relational core runs with only values and an explicit clock."""
import hashlib
import json
from pathlib import Path
import random
import re
import unittest

from test_amae import ROOT, run, setUpModule

DRIVER = '''written by "bonds-tests"
learn "bonds.amae"
soul probe
    note "sentinel" = "unchanged"
    hear world into line
    while line != 0
        let q = meaning of line
        let op = q["op"]
        if op == "match"
            perform gs_match with q["p"], q["a"], q["likes"], q["seats"] into result
        end
        if op == "allowed"
            perform gs_match_allowed with q["p"], q["a"], q["likes"], q["seats"], q["allowed"] into result
        end
        if op == "health"
            perform trust_health with q["positive"], q["negative"] into result
        end
        if op == "relate"
            perform trust_relate with q["old"], q["moments"], q["at"] into result
        end
        if op == "bytes"
            perform trust_bytes with q["state"] into packed
            perform trust_from_bytes with packed into state
            perform trust_bytes with state into again
            result = {"bytes": packed, "again": again, "state": state}
        end
        if op == "forgive"
            perform trust_forgive with q["state"], q["at"], q["reason"] into result
        end
        if op == "spoiled"
            perform trust_spoiled with q["state"] into result
        end
        if op == "wary"
            perform trust_wariness with q["state"], q["weighty"] into result
        end
        if op == "observe"
            perform mediate_observe with q["state"], q["seen"], q["look"], q["settings"] into result
        end
        if op == "restored"
            perform mediate_restored with q["state"], q["side"], q["at"] into result
        end
        if op == "part"
            perform part_reconcile with q["state"], q["leaving"], q["held"], q["ticking"] into result
        end
        if op == "order"
            perform gs_order with q["items"], q["keys"] into result
        end
        say json of result
        say note "sentinel"
        hear world into line
    end
end
'''


def moments(**extra):
    m = dict.fromkeys(['positive', 'criticism', 'contempt', 'defensiveness',
                      'stonewalling', 'new scars', 'distance scars', 'bids',
                      'towards', 'away', 'against'], 0)
    m.update(phase='', language='', members={}, told=[], partner={'name': 'web'})
    m.update(extra)
    return m


def reference(ps, ns, likes, seats, allowed):
    """Queue-based deferred acceptance, independent of the library's chains."""
    queue = list(ps)
    nexts = dict.fromkeys(ps, 0)
    held = {n: [] for n in ns}
    rank = {n: {p: i for i, p in enumerate(likes[n])} for n in ns}
    while queue:
        p = queue.pop(0)
        if nexts[p] == len(likes[p]):
            continue
        n = likes[p][nexts[p]]
        nexts[p] += 1
        if p not in rank[n] or not allowed.get(p + ' ' + n, 1):
            queue.append(p)
            continue
        held[n].append(p)
        held[n].sort(key=rank[n].get)
        if len(held[n]) > seats[n]:
            queue.append(held[n].pop())
    return {p: next((n for n in ns if p in held[n]), 'nowhere') for p in ps}


def blocking_pairs(ps, ns, ranks, seats, homes, allowed):
    """Enumerate mutually acceptable pairs preferring each other strictly.

    An unfilled seat prefers any acceptable proposer; an unmatched proposer
    prefers any acceptable seat. Equal original ranks do not block (weak
    stability); refined ranks below also check the deterministic strict order.
    """
    held = {n: [p for p in ps if homes[p] == n] for n in ns}
    blockers = []
    for p in ps:
        for n in ns:
            if (n not in ranks[p] or p not in ranks[n] or
                    not allowed.get(p + ' ' + n, 1) or homes[p] == n):
                continue
            if homes[p] != 'nowhere' and ranks[p][n] >= ranks[p][homes[p]]:
                continue
            if len(held[n]) < seats[n] or any(ranks[n][p] < ranks[n][q] for q in held[n]):
                blockers.append((p, n))
    return blockers


class Bonds(unittest.TestCase):
    def ask(self, *queries):
        life = run(DRIVER, given=''.join(json.dumps(q) + '\n' for q in queries))
        self.assertEqual(life.code, 0, life.err)
        self.assertEqual(life.lines[1::2], ['unchanged'] * len(queries))
        return [json.loads(x) for x in life.lines[::2]]

    def test_random_capacities_ties_and_allowed(self):
        rng = random.Random(901)
        queries, expected = [], []
        for case in range(70):
            ps = ['p' + str(i) for i in range(rng.randrange(1, 15))]
            ns = ['n' + str(i) for i in range(rng.randrange(1, 7))]
            # Equal rank keys retain input order, as sorted/gs_order do.
            likes = {x: sorted([y for y in other if rng.random() > .2],
                               key=lambda _: rng.randrange(3))
                     for names, other in [(ps, ns), (ns, ps)] for x in names}
            seats = {n: rng.randrange(4) for n in ns}
            allowed = {p + ' ' + n: 0 for p in ps for n in ns if rng.random() < .2}
            for op, filt in [('match', {}), ('allowed', allowed)]:
                queries.append(dict(op=op, p=' '.join(ps), a=' '.join(ns),
                                    likes={x: ' '.join(y) for x, y in likes.items()},
                                    seats=seats, allowed=filt))
                expected.append(reference(ps, ns, likes, seats, filt))
        self.assertEqual(self.ask(*queries), expected)

    def test_ranked_capacity_matching_has_no_blocking_pairs(self):
        rng = random.Random(1907)
        queries, cases = [], []
        for _ in range(60):
            ps = ['p' + str(i) for i in range(rng.randint(2, 6))]
            ns = ['a' + str(i) for i in range(rng.randint(1, 4))]
            seats = {n: rng.randint(0, 3) for n in ns}
            seats[ns[0]] = 2  # Every instance exercises an acceptor with capacity > 1.
            ranks = {x: {y: rng.randrange(3) for y in other if rng.random() > .15}
                     for names, other in [(ps, ns), (ns, ps)] for x in names}
            for custom in (False, True):
                prefixes = ('pod:', ' node:') if custom else ('proposer:', ' acceptor:')
                def tie(x, y):
                    p, a = (x, y) if x in ps else (y, x)
                    return hashlib.sha256((prefixes[0] + p + prefixes[1] + a).encode()).hexdigest()
                likes = {x: sorted(ranks[x], key=lambda y: (ranks[x][y], tie(x, y), y))
                         for x in ranks}
                # Input order deliberately differs from the SHA order.
                supplied = {x: ' '.join(reversed(list(ranks[x]))) for x in ranks}
                supplied['@ranks'] = ranks
                if custom:
                    supplied['@tie_format'] = dict(proposer=prefixes[0], acceptor=prefixes[1])
                allowed = {p + ' ' + n: 0 for p in ps for n in ns if rng.random() < .15}
                queries.append(dict(op='allowed', p=' '.join(ps), a=' '.join(ns),
                                    likes=supplied, seats=seats, allowed=allowed))
                cases.append((ps, ns, ranks, likes, seats, allowed))
        for homes, (ps, ns, ranks, likes, seats, allowed) in zip(self.ask(*queries), cases):
            self.assertEqual(homes, reference(ps, ns, likes, seats, allowed))
            self.assertEqual(blocking_pairs(ps, ns, ranks, seats, homes, allowed), [])
            strict = {x: {y: i for i, y in enumerate(ys)} for x, ys in likes.items()}
            self.assertEqual(blocking_pairs(ps, ns, strict, seats, homes, allowed), [])
            for n in ns:
                self.assertLessEqual(sum(home == n for home in homes.values()), seats[n])

    def test_empty_matching(self):
        self.assertEqual(self.ask(dict(op='match', p='', a='', likes={}, seats={})), [{}])

    def test_stable_order(self):
        self.assertEqual(self.ask(dict(op='order', items=['c','b','a','d'],
                                       keys=[[1],[0],[1],[0]])), [['b','d','c','a']])

    def test_gottman_ratio_boundaries(self):
        pairs = [(0, 0), (0, .009), (0, .01), (5, 1), (4.99, 1), (1, 1), (.99, 1)]
        self.assertEqual(self.ask(*(dict(op='health', positive=p, negative=n) for p,n in pairs)),
                         ['stable','stable','failing','stable','at risk','at risk','failing'])

    def test_gottman_turning_boundaries(self):
        qs = [dict(op='relate', old={}, moments=moments(bids=b, towards=t), at=0)
              for b,t in [(19,0),(100,32),(100,33),(100,85),(100,86)]]
        self.assertEqual([r['health'] for r in self.ask(*qs)],
                         ['stable','failing','at risk','at risk','stable'])

    def test_trust_fades_scars_and_history_survive(self):
        old = dict(positive=100, scars=4, history=[dict(at='old', what=str(i)) for i in range(10)])
        r, = self.ask(dict(op='relate', old=old, moments=moments(positive=1, told=['new']), at=0))
        self.assertEqual(r['state']['positive'], 100)
        self.assertEqual(r['state']['scars'], 4)
        self.assertEqual(len(r['state']['history']), 10)
        self.assertEqual(r['state']['history'][-1], dict(at='1970-01-01T00:00:00Z', what='new'))

    def test_bytes_roundtrip_fixed_order_and_defaults(self):
        a, b = self.ask(dict(op='bytes', state=dict(scars=3, positive=1.25, health='failing',
                          members={'z': {'uid': 'z', 'restarts': 2}, 'a': {'uid': 'a'}})),
                        dict(op='bytes', state=dict(health='failing', positive=1.25, scars=3,
                          members={'a': {'uid': 'a'}, 'z': {'restarts': 2, 'uid': 'z'}})))
        self.assertEqual(a['bytes'], b['bytes'])
        self.assertEqual(a['bytes'], a['again'])
        self.assertEqual(a['state']['scars'], 3)
        self.assertEqual(a['state']['history'], [])
        self.assertNotRegex(a['bytes'], r'\b(true|false|null)\b')

    def test_forgiveness_preserves_scars_and_new_scars_remain_unforgiven(self):
        st = dict(health='failing', scars=4, step=12)
        forgiven, = self.ask(dict(op='forgive', state=st, at=0, reason='reconciled'))
        self.assertEqual(forgiven['scars'], 4)
        self.assertEqual(forgiven['forgiven'], [dict(scar=i, step=12,
                         at='1970-01-01T00:00:00Z', reason='reconciled') for i in range(1, 5)])
        self.assertEqual(self.ask(dict(op='spoiled', state=forgiven)), [0])
        repeated, = self.ask(dict(op='forgive', state=forgiven, at=100, reason='again'))
        self.assertEqual(repeated, forgiven)
        r, = self.ask(dict(op='relate', old=forgiven,
                          moments=moments(criticism=1, **{'new scars': 3}), at=5))
        self.assertEqual(r['state']['scars'], 7)
        self.assertEqual(r['state']['step'], 13)
        self.assertEqual(self.ask(dict(op='spoiled', state=r['state'])), [1])
        wire, = self.ask(dict(op='bytes', state=r['state']))
        self.assertEqual(wire['state'], r['state'])
        self.assertEqual(wire['bytes'], wire['again'])

    def test_replay_and_fading_depend_on_calls_not_elapsed_time(self):
        def replay(times):
            st = dict(positive=123.45)
            for at in times:
                r, = self.ask(dict(op='relate', old=st, moments=moments(), at=at))
                st = r['state']
            wire, = self.ask(dict(op='bytes', state=st))
            return wire
        first = replay([0, 1, 2])
        self.assertEqual(first, replay([0, 1, 2]))
        later = replay([500, 90000, 1800000000])
        first['state'].pop('lastSeen'); later['state'].pop('lastSeen')
        self.assertEqual(first['state'], later['state'])
        self.assertEqual(first['state']['step'], 3)
        self.assertEqual(first['state']['positive'], 119.79)

    def test_serialization_rejects_nonfinite_values_at_any_depth(self):
        for expression in ['huge', '0 - huge', 'huge - huge']:
            for slot in ['positive', 'members', 'extension']:
                value = '{"nested": [' + expression + ']}' if slot != 'positive' else expression
                source = ('written by "bonds-tests"\nlearn "bonds.amae"\nsoul probe\n'
                          'let huge = number of "1e999"\n'
                          'endure\nperform trust_bytes with {"' + slot + '": ' + value + '} into packed\n'
                          'say "accepted"\nwhen it hurts as pain\nsay "rejected"\nend\nend\n')
                life = run(source)
                self.assertEqual(life.code, 0, life.err)
                self.assertEqual(life.lines, ['rejected'])
        # Quoted spellings are ordinary text, not numeric errors.
        r, = self.ask(dict(op='bytes', state=dict(history=[dict(at='nan', what='inf -inf')])) )
        self.assertEqual(r['bytes'], r['again'])

    def test_spoiled_and_wariness(self):
        qs = [dict(op='spoiled', state=dict(health=h, scars=s))
              for h,s in [('failing',2),('failing',3),('at risk',3)]]
        qs += [dict(op='wary', state=dict(health=h, scars=2), weighty=w)
               for h,w in [('stable',0),('at risk',0),('failing',1)]]
        self.assertEqual(self.ask(*qs), [0,1,0,2,5,24])

    def observe(self, st, manager, value, look, agreed='', parted=''):
        r, = self.ask(dict(op='observe', state=st, seen=dict(side=manager,
                          value=str(value), parts=['spec','replicas'], agreed=agreed, parted=parted),
                          look=look, settings=dict(patience=6, threshold=3, at=0)))
        return r

    def opened(self):
        st = {}
        for i in range(4):
            r = self.observe(st, ['a','b'][i % 2], i % 2, i)
            st = r['state']
        self.assertEqual(st['resolution'], 'open')
        self.assertEqual(r['said'][0]['reason'], 'Conflict')
        return st

    def test_mediation_consent_and_successful_restore(self):
        r = self.observe(self.opened(), 'b', 1, 4, agreed='a')
        self.assertEqual(r['state']['resolution'], 'consent')
        self.assertEqual(r['restore'], 'a')
        self.assertEqual([e['reason'] for e in r['said']], ['Agreed'])
        st, = self.ask(dict(op='restored', state=r['state'], side='a', at=0))
        self.assertEqual(st['restore'], dict(side='a', value='0'))
        self.assertEqual(st['history'][-1]['what'], 'Restored spec.replicas to a')
        r = self.observe(st, 'a', 0, 5, agreed='a')
        self.assertEqual(r['said'], [])
        self.assertEqual(r['state']['scars'], 0)

    def test_mediation_yield_and_part(self):
        r = self.observe(self.opened(), 'b', 1, 9)
        self.assertEqual(r['state']['resolution'], 'yielded')
        self.assertEqual(r['restore'], 'a')
        for i in range(3):
            st, = self.ask(dict(op='restored', state=r['state'], side='a', at=0))
            r = self.observe(st, 'b', 1, 10+i)
        self.assertEqual(r['state']['resolution'], 'parted')
        self.assertEqual(r['state']['scars'], 3)
        self.assertEqual(r['restore'], '')
        self.assertEqual(r['said'][0]['reason'], 'Parted')

    def test_parting_action_order_and_refusal(self):
        q = dict(op='part', state={}, leaving=[dict(id='n', accepting=1, departing=1)],
                 held=[dict(id='p', kind='group', can_move=1, holder='n', ready=1)], ticking=1)
        r, = self.ask(q)
        self.assertEqual(r['acts'], [dict(op='close', id='n'), dict(op='closing', id='n'),
                                    dict(op='release', id='p'), dict(op='released', id='p', holder='n'),
                                    dict(op='done')])
        q['state'] = r['state']; q['leaving'][0]['accepting'] = 0
        q['ticking'] = 0
        for _ in range(8):
            r, = self.ask(q); q['state'] = r['state']
        self.assertEqual(r['state']['refused'], 0)
        q['ticking'] = 1
        for _ in range(6):
            r, = self.ask(q); q['state'] = r['state']
        self.assertEqual(r['acts'], [dict(op='release', id='p'), dict(op='retry', id='p'), dict(op='done')])
        q['held'] = []
        r, = self.ask(q)
        self.assertEqual(r['acts'], [dict(op='departed', id='n'), dict(op='summary', id='n', count=1),
                                    dict(op='done')])

    def test_parting_waits_for_replacement_group_readiness(self):
        q = dict(op='part', state={}, leaving=[dict(id='a', accepting=0, departing=1)],
                 held=[dict(id=x, kind='g', can_move=1, holder='a', ready=1) for x in ['one','two']],
                 ticking=1)
        r, = self.ask(q); q['state'] = r['state']
        q['held'][0]['ready'] = 0
        r, = self.ask(q); q['state'] = r['state']
        self.assertEqual(r['acts'], [dict(op='done')])
        q['held'][0] = dict(id='replacement', kind='g', can_move=1, holder='elsewhere', ready=0)
        r, = self.ask(q); q['state'] = r['state']
        self.assertEqual(r['acts'], [dict(op='waiting_replacement', id='g', holder='a'), dict(op='done')])
        r, = self.ask(q); q['state'] = r['state']
        self.assertEqual(r['acts'], [dict(op='done')])
        q['held'][0]['ready'] = 1
        r, = self.ask(q)
        self.assertEqual(r['acts'], [dict(op='release', id='two'),
                                    dict(op='released', id='two', holder='a'), dict(op='done')])

    def test_parting_immovable_resources_do_not_block_other_holders(self):
        q = dict(op='part', state={}, ticking=1,
                 leaving=[dict(id=x, accepting=0, departing=1) for x in ['a','b','c']],
                 held=[dict(id='fixed', kind='g', can_move=0, holder='a', ready=1),
                       dict(id='movable', kind='h', can_move=1, holder='b', ready=1)])
        r, = self.ask(q)
        self.assertEqual(r['acts'], [dict(op='blocked', id='a', count=1, holder='a'),
                                    dict(op='release', id='movable'),
                                    dict(op='released', id='movable', holder='b'),
                                    dict(op='departed', id='c'), dict(op='summary', id='c', count=0),
                                    dict(op='done')])
        self.assertEqual(q['state'], {})
        self.assertNotIn('acts', r['state'])

    def test_helpers_and_long_lived_state(self):
        source = '\n'.join([
            'written by "bonds-tests"', 'learn "bonds.amae"', 'soul probe',
            'perform seconds_of with "2024-02-29T12:34:56Z" into at',
            'perform stamp_of with at into stamp', 'say stamp',
            'perform two_digits with 7 into n', 'say n',
            'perform field with {"empty": ""}, "empty", 42 into n', 'say n',
            'perform earlier with [1, "a"], [1, "b"] into n', 'say n', 'end', ''])
        life = run(source)
        self.assertEqual(life.code, 0, life.err)
        self.assertEqual(life.lines, ['2024-02-29T12:34:56Z', '07', '42', '1'])
        old = dict(scars=77, history=[dict(at='old', what=str(i)) for i in range(80)])
        r, = self.ask(dict(op='relate', old=old, moments=moments(told=['last']), at=0))
        self.assertEqual(r['state']['scars'], 77)
        self.assertEqual([h['what'] for h in r['state']['history']],
                         [str(i) for i in range(71, 80)] + ['last'])
        q = dict(op='part', state={}, ticking=1,
                 leaving=[dict(id=('from' if i == 0 else 'holder ' + str(i)), accepting=0, departing=0) for i in range(80)],
                 held=[])
        r, = self.ask(q)
        self.assertEqual(len(r['state']['known']), 80)
        self.assertEqual(r['acts'], [dict(op='done')])

    def test_library_has_no_effects(self):
        source = Path(ROOT, 'lib/bonds.amae').read_text()
        code = re.sub(r'"(?:\\.|[^"\\])*"|#[^\n]*', '', source)
        self.assertNotRegex(code, r'\b(learn|now|world|file|note|say|cry|fate)\b')

    def test_library_names_are_neutral(self):
        source = Path(ROOT, 'lib/bonds.amae').read_text()
        self.assertNotRegex(source.lower(), r'\b(kubernetes|kubectl|pods?|nodes?|manager|evict|cordon|annotate)\b')
