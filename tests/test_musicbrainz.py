"""The generator of the plugins made from MusicBrainz, on recorded answers: no request leaves this computer.

    python3 -m unittest discover -s tests

The answers have the form MusicBrainz's web service and Wikidata's query service give them, cut down by hand and
made up in their numbers (both are public domain, CC0).
"""
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'generators'))

import hosted  # noqa: E402
import musicbrainz_lists as ml  # noqa: E402
import static_plugin  # noqa: E402
import wikidata_songs as ws  # noqa: E402
from test_generators import only_these  # noqa: E402

NOW = datetime.datetime(2026, 12, 22, 3, 0, tzinfo=datetime.timezone.utc)


def mbid(n):
    return '%08x-0000-4000-8000-%012x' % (n, n)


def credit(*names):
    out = []
    for n in names:
        name, sort = n if isinstance(n, tuple) else (n, n)
        out.append({'name': name, 'joinphrase': '', 'artist': {'id': mbid(sum(map(ord, name))), 'name': name, 'sort-name': sort, 'disambiguation': ''}})
    return out


def recording(n, title, *names, **more):
    return dict({'id': mbid(n), 'title': title, 'artist-credit': credit(*names), 'length': 180_000 + n, 'video': False, 'disambiguation': ''}, **more)


def relation(rec, number='', **more):
    return dict({'type': 'part of', 'target-type': 'recording', 'recording': rec, 'attribute-values': {'number': number} if number else {}, 'attributes': [], 'begin': None}, **more)


def edition(tracks, date='1994', status='Official', kind='Album'):
    return {'id': mbid(len(tracks)), 'status': status, 'date': date, 'release-group': {'primary-type': kind},
            'media': [{'tracks': [{'title': r['title'], 'artist-credit': r['artist-credit'], 'recording': r} for r in tracks]}]}


class Recorded(static_plugin.Source):
    """Both sources at once. [fail]: a part of an address or of a question that gets no answer."""

    def __init__(self, fail=None):
        super().__init__(sleep=lambda s: None)
        self.fail, self.asked_for, self.gone, self.busy, self.last = fail, [], (), (), None
        eighties = [recording(500 + i, 'Song %d' % i, 'Group %d' % i) for i in range(12)]
        self.answers = {
            'series/' + ml.EUROVISION: {'relations': [{'target-type': 'series', 'series': {'id': mbid(1000 + i), 'name': '%s in the Eurovision Song Contest' % c}, 'attribute-values': {}}
                                                     for i, c in enumerate(['Italy', 'Israel', 'the Moon'])] + [{'target-type': 'series', 'series': {'id': mbid(1), 'name': 'Eurovision Song Contest'}, 'attribute-values': {}}]},
            'series/' + mbid(1000): {'relations': [relation(recording(y, 'Canzone del %d' % y, 'Cantante %d' % y), str(y)) for y in range(1956, 2027)]},
            'series/' + mbid(1001): {'relations': [relation(recording(1, 'הללויה', ('חלב ודבש', 'Milk and Honey')), '1979')]
                                     + [relation(recording(3000 + y, 'Shir %d' % y, 'Singer %d' % y), str(y)) for y in range(1973, 2020) if y != 1979]},
            'series/' + mbid(1002): {'relations': [relation(recording(7000 + i, 'One small step', 'Neil'), str(1969 + i)) for i in range(3)]},
            'series/' + ml.WINNERS['eurovision']: {'relations': [relation(recording(2, 'הללויה', ('חלב ודבש', 'Milk and Honey')), '1979')] + [relation(r, str(1980 + i)) for i, r in enumerate(eighties)]},
            'series/' + ml.WINNERS['sanremo']: {'relations': [relation(r, str(1980 + i)) for i, r in enumerate(eighties)]},
            'series/' + ml.WINNERS['melodifestivalen']: {'relations': [relation(r, str(1980 + i)) for i, r in enumerate(eighties)]},
            'series/' + ml.ALBUMS['sanremo'][1]: {'relations': [{'target-type': 'release_group', 'release_group': {'id': mbid(g), 'title': t}, 'attribute-values': {}} for g, t in (
                (2001, 'Sanremo 2024'), (2002, 'Sanremo 88'), (2003, 'Sanremo 2002'), (2004, 'Nata per unire: Sanremo 2011: 150º Unità d’Italia'), (2005, 'Super Sanremo 2024'))]},
            'series/' + ml.ALBUMS['melodifestivalen'][1]: {'relations': []},
            'release/' + mbid(2001): {'releases': [edition(eighties[:8])]},
            'release/' + mbid(2005): {'releases': [edition(eighties[6:])]},
            # The first edition that is official and an album: not the promotion, nor the later one with more on it.
            'release/' + mbid(4001): {'releases': [edition([recording(800 + i, 'Demo %d' % i, 'Elton') for i in range(6)], '1993', 'Promotion'),
                                                   edition([recording(820 + i, 'Extra %d' % i, 'Elton') for i in range(20)], '2003'),
                                                   edition([recording(840 + i, 'Circle %d' % i, 'Carmen', isrcs=['USWD19400%03d' % i]) for i in range(6)]
                                                           + [recording(860, '[silence]', 'Carmen'), recording(861, 'Trailer', 'Carmen', video=True), recording(862, 'Voices', '[dialogue]')])]},
            'release/' + mbid(4002): {'releases': [edition([recording(870, 'The one song', 'Rembrandts')], kind='Single')]},
            'release/' + mbid(4003): {'releases': [edition([recording(880 + i, 'Calm %d' % i, 'C418') for i in range(7)])]},
            'work/' + mbid(90001): {'relations': [relation(rec, type='performance', attributes=at) for rec, at in [
                (recording(900, 'Hallelujah', 'Leonard Cohen', isrcs=['x']), []), (recording(901, 'Hallelujah', 'Leonard Cohen', disambiguation='live, 1985'), []), (recording(902, 'Hallelujah (live)', 'Jeff Buckley'), ['cover']),
                (recording(903, 'Hallelujah', 'Jeff Buckley'), ['cover']), (recording(904, 'Hallelujah', 'Nobody Knows Me'), ['cover']), (recording(905, 'Hallelujah', 'John Cale'), ['cover', 'live'])]
                + [(recording(910 + i, 'Hallelujah', 'Singer %c' % (65 + i)), ['cover']) for i in range(10)]]},
            # No recording of who made it: a list of copies.
            'work/' + mbid(90002): {'relations': [relation(recording(950 + i, 'Yesterday', 'Singer %c' % (65 + i)), type='performance', attributes=['cover']) for i in range(12)]},
        }

    def json(self, url, data=None, headers=None):
        what = urllib.parse.parse_qs(data.decode())['query'][0] if data else urllib.parse.unquote_plus(url)
        if self.last is not None and len(self.asked_for) >= self.last:
            raise static_plugin.TimeUp('the time is up')
        self.asked_for.append(what)
        if any(g in what for g in self.gone):
            raise static_plugin.NotThere('HTTP 404')
        if any(g in what for g in self.busy):
            raise static_plugin.SourceError('HTTP 503')
        if self.fail and self.fail in what:
            raise static_plugin.SourceError('HTTP 503')
        return {'results': {'bindings': [{k: {'value': str(v)} for k, v in r.items()} for r in self.table(what)]}} if data else self.answer(url)

    def answer(self, url):
        path, _, query = url.removeprefix(ml.API).partition('?')
        q = urllib.parse.parse_qs(query)
        if path == 'recording':
            return {'recordings': [{'id': i, 'isrcs': ['GBAAA00%05d' % int(i[:8], 16)]} for i in re.findall(r'[0-9a-f-]{36}', q['query'][0])]}
        return self.answers[path + ('/' + q['release-group'][0] if path == 'release' else '')]

    def table(self, query):
        uri = lambda n: ws.ENTITY + 'Q%d' % n  # noqa: E731
        if 'wdt:P406' in query:
            film, series, game = [dict({'f': uri(36479), 'links': 133, 'name': 'The Liar King', 'title': 'The Lion King (1994 film)', 'day': d, 'a': uri(2), 'pages': 18, 'group': mbid(4001)}) for d in ('1994-06-15T00:00:00Z', '2003-01-01T00:00:00Z')], [
                {'f': uri(79784), 'links': 110, 'name': 'Friends', 'a': uri(3), 'pages': 25, 'group': mbid(4002)}], [{'f': uri(49740), 'links': 156, 'name': 'Minecraft', 'a': uri(4), 'pages': 9, 'group': mbid(4003)}]
            return film if 'Q11424' in query else series if 'Q5398426' in query else game
        if 'wdt:P435' in query:
            return [{'s': uri(11), 'links': 40, 'v': mbid(90001)}, {'s': uri(12), 'links': 50, 'v': mbid(90002)}] if 'wd:Q7366' in query else [{'s': uri(13), 'links': 15, 'v': 'not an id'}]
        if 'wdt:P434' in query:
            return [{'m': m, 'links': {'Jeff Buckley': 60, 'Leonard Cohen': 90}.get(name, 5 + ord(name[-1]) - 65)} for name in ['Jeff Buckley', 'Leonard Cohen', 'John Cale'] + ['Singer %c' % (65 + i) for i in range(12)]
                    for m in [credit(name)[0]['artist']['id']] if m in query]
        return [dict({'s': uri(n), 'k': k, 'v': v}, **p) for n, title, artist in ((11, 'Hallelujah', 'Leonard Cohen'), (12, 'Yesterday', 'The Beatles'), (13, 'X', 'Y'))
                for k, v, p in (('label:en', title, {}), ('artist:en', artist, {'p': uri(n + 100), 'n': 90}))]


class Lists(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def run_it(self, *args, now=NOW, fail=None, last=None, **answers):
        source = Recorded(fail)
        source.answers.update(answers.get('answers', {}))
        source.gone, source.busy, source.last = answers.get('gone', ()), answers.get('busy', ()), last
        out = io.StringIO()
        with redirect_stdout(out):
            code = ml.main(['x', '--out', self.dir, *args], ml.MusicBrainz(source), ws.Wikidata(source), now)
        return code, out.getvalue(), source

    def read(self, *path):
        with open(os.path.join(self.dir, *path), encoding='utf-8') as f:
            return json.load(f)

    def songs(self, plugin, pid):
        return ['%s - %s' % (t['title'], ', '.join(t['artists'])) for t in self.read(plugin, 'playlist', pid + '.json')['tracks']]

    def offered(self, plugin):
        return [p['id'] for p in self.read(plugin, 'playlists.json')['playlists']]

    def test_contests(self):
        code, out, _ = self.run_it('--only', 'song-contests')
        self.assertEqual(0, code, out)
        # A country with a few songs and a year with one or two have no list; the years with other songs on their albums neither.
        self.assertEqual(['eurovision-winners', 'eurovision-italy', 'eurovision-israel', 'sanremo-winners', 'sanremo-2024', 'melodifestivalen-winners'],
                         sorted(self.offered('song-contests'), key=['eurovision-winners', 'eurovision-italy', 'eurovision-israel', 'sanremo-winners', 'sanremo-2024', 'melodifestivalen-winners'].index))
        self.assertEqual('Canzone del 2026 - Cantante 2026', self.songs('song-contests', 'eurovision-italy')[0], 'the last one first')
        self.assertEqual(12, len(self.songs('song-contests', 'sanremo-2024')), 'the songs of its two albums, each once')
        winner = self.read('song-contests', 'playlist', 'eurovision-winners.json')['tracks'][-1]
        self.assertEqual((['Milk and Honey'], 'GBAAA0000002'), (winner['artists'], winner['isrc']), 'a name in another alphabet as the services write it, and the code')

    def test_a_year_begins_with_its_winner(self):
        source = Recorded()
        countries = [{'target-type': 'series', 'series': {'id': mbid(1100 + i), 'name': 'Land %c in the Eurovision Song Contest' % (65 + i)}, 'attribute-values': {}} for i in range(8)]
        lands = {'series/' + mbid(1100 + i): {'relations': [relation(recording(20000 + 100 * i + y - 1956, 'הללויה' if (i, y) == (5, 1979) else 'Tune %d %d' % (i, y), 'Act %d' % i), str(y)) for y in range(1956, 2027)]} for i in range(8)}
        self.run_it('--only', 'song-contests', answers=dict(lands, **{'series/' + ml.EUROVISION: {'relations': countries + source.answers['series/' + ml.EUROVISION]['relations']}}))
        self.assertEqual(['הללויה - Milk and Honey', 'הללויה - Act 5', 'Canzone del 1979 - Cantante 1979', 'Tune 0 1979 - Act 0'], self.songs('song-contests', 'eurovision-1979')[:4])
        about = {y: self.read('song-contests', 'playlist', 'eurovision-%d.json' % y)['playlist']['description'] for y in (1979, 2020)}
        self.assertEqual((True, False), tuple('winner' in about[y] for y in (1979, 2020)))

    def test_soundtracks(self):
        code, out, _ = self.run_it('--only', 'soundtracks')
        self.assertEqual(0, code, out)
        self.assertEqual(['film-q36479', 'game-q49740'], self.offered('soundtracks'), 'one song is not a soundtrack')
        page = self.read('soundtracks', 'playlist', 'film-q36479.json')
        self.assertEqual('The Lion King (1994)', page['playlist']['name'])
        self.assertEqual(['Circle %d' % i for i in range(6)], [t['title'] for t in page['tracks']])
        self.assertEqual({'id': mbid(840), 'title': 'Circle 0', 'artists': ['Carmen'], 'url': 'https://musicbrainz.org/recording/' + mbid(840), 'durationMs': 180840, 'isrc': 'USWD19400000'}, page['tracks'][0])
        self.assertEqual('Minecraft (game)', self.read('soundtracks', 'playlist', 'game-q49740.json')['playlist']['name'])

    def test_covers(self):
        code, out, _ = self.run_it('--only', 'song-covers')
        self.assertEqual(0, code, out)
        self.assertEqual(['song-q11'], self.offered('song-covers'))
        songs = self.songs('song-covers', 'song-q11')
        self.assertEqual(['Hallelujah - Leonard Cohen', 'Hallelujah - Jeff Buckley', 'Hallelujah - Singer J'], songs[:3], 'who made it, then the best known')
        self.assertEqual(12, len(songs), 'nobody unknown, nothing live, everybody once')

    def test_what_is_there_is_asked_for_again_every_four_weeks(self):
        def albums(now):
            return sum('release-group' in a for a in self.run_it('--only', 'soundtracks', now=now)[2].asked_for)

        self.assertEqual(3, albums(NOW))
        weeks = [albums(NOW + datetime.timedelta(days=7 * i)) for i in range(1, 5)]
        self.assertEqual(3, sum(weeks), 'each once, the one that turned out to have no list too')
        for i in range(40, 44):
            shutil.rmtree(os.path.join(self.dir, 'soundtracks'))
            self.assertEqual(3, albums(NOW + datetime.timedelta(days=7 * i)), 'what is not there is asked for whatever the week')

    def test_the_time_is_up(self):
        code, out, _ = self.run_it('--only', 'soundtracks', last=4)
        self.assertEqual((0, ['film-q36479']), (code, self.offered('soundtracks')), out)
        self.assertIn('the rest at the next run', out)
        self.assertIn('1 playlists made, 1 offered, 2 without a list', out)
        self.run_it('--only', 'soundtracks')
        self.assertEqual(['film-q36479', 'game-q49740'], self.offered('soundtracks'))

    def test_the_contests_go_on_where_the_last_run_stopped(self):
        """However little time each run has, they get to the end, and nothing is asked twice in a week."""
        def answers(source):  # but for the codes, asked for last and all together
            return [a for a in source.asked_for if 'rid:' not in a]

        whole = len(answers(self.run_it('--only', 'song-contests')[2]))
        before = self.offered('song-contests')
        shutil.rmtree(os.path.join(self.dir, 'song-contests'))
        asked = []
        for run in range(20):
            asked += answers(self.run_it('--only', 'song-contests', last=3, now=NOW + datetime.timedelta(hours=run))[2])
            if os.path.exists(os.path.join(self.dir, 'song-contests', 'playlists.json')):
                break
        self.assertEqual(before, self.offered('song-contests'))
        self.assertEqual((whole, len(asked)), (len(asked), len(set(asked))))
        again = answers(self.run_it('--only', 'song-contests', now=NOW + datetime.timedelta(days=7))[2])
        self.assertEqual(whole, len(again), 'a week later all of it, for what changed')

    def test_the_contests_wait_for_a_busy_source_as_long_as_they_have_time(self):
        for times, minutes, rests in ((2, 40, [120, 300]), (9, 40, [120, 300, 600]), (9, 6, [120])):
            with self.subTest(times=times, minutes=minutes):
                shutil.rmtree(os.path.join(self.dir, 'song-contests'), ignore_errors=True)
                source, slept = Recorded(), []
                plain_answer, source.clock = source.answer, lambda: sum(slept)
                source.sleep = slept.append
                left = [times]

                def answer(url):
                    if mbid(1001) in url and left[0]:
                        left[0] -= 1
                        raise static_plugin.SourceError('HTTP 503')
                    return plain_answer(url)
                source.answer = answer
                with redirect_stdout(io.StringIO()):
                    code = ml.main(['x', '--out', self.dir, '--only', 'song-contests', '--minutes', str(minutes)], ml.MusicBrainz(source), ws.Wikidata(source), NOW)
                self.assertEqual((int(times == 9), rests), (code, slept))

    def test_without_their_codes_the_contests_are_made_all_the_same(self):
        """The codes are asked for last: a source too busy for them, or no time left, leaves them for the next run, not the playlists."""
        whole = self.run_it('--only', 'song-contests')[2]
        offered = self.offered('song-contests')
        def codes():
            return sum('isrc' in t for t in self.read('song-contests', 'playlist', 'eurovision-winners.json')['tracks'])
        all_codes, first = codes(), next(i for i, a in enumerate(whole.asked_for) if 'rid:' in a)
        self.assertGreater(all_codes, 0)
        for how in ({'busy': ('rid:',)}, {'last': first}):
            with self.subTest(how):
                shutil.rmtree(os.path.join(self.dir, 'song-contests'))
                code, out, _ = self.run_it('--only', 'song-contests', **how)
                self.assertEqual((0, offered, 0), (code, self.offered('song-contests'), codes()), out)
                self.assertRegex(out, 'without their ISRC|left for the next run')
                again = self.run_it('--only', 'song-contests')[2].asked_for
                self.assertEqual(all_codes, codes())
                self.assertTrue(again and all('rid:' in a for a in again), 'only what was missing')
        with open(os.path.join(self.dir, 'song-contests', 'kept.json')) as f:
            kept = json.load(f)
        for strange in (5, [], {'x': 5, 'y': 'not a code'}):
            kept['codes'][1] = strange
            with open(os.path.join(self.dir, 'song-contests', 'kept.json'), 'w') as f:
                json.dump(kept, f)
            self.assertEqual((0, all_codes), (self.run_it('--only', 'song-contests')[0], codes()))

    def test_unfinished_contests_go_on_however_many_weeks_it_takes(self):
        week, runs = NOW, 0
        while not os.path.exists(os.path.join(self.dir, 'song-contests', 'playlists.json')):
            runs += 1
            self.assertLess(runs, 60, 'it never ends')
            self.run_it('--only', 'song-contests', now=week, last=3)
            week += datetime.timedelta(days=7)
        self.assertGreater(runs, 1)
        self.assertTrue([a for a in self.run_it('--only', 'song-contests', now=week + datetime.timedelta(days=7))[2].asked_for if 'rid:' not in a], 'once whole, the next week asks again')

    def test_a_cover_without_its_codes_is_asked_for_at_the_next_run(self):
        self.run_it('--only', 'song-covers', busy=('rid:',))
        def codes():
            return [t['isrc'] for p in self.offered('song-covers') for t in self.read('song-covers', 'playlist', p + '.json')['tracks'] if 'isrc' in t]
        few = len(codes())
        for days in (7, 14):
            self.run_it('--only', 'song-covers', now=NOW + datetime.timedelta(days=days))
            if days == 7:
                self.assertGreater(len(codes()), few)
        self.assertFalse([k for k in self.read('song-covers', 'kept.json') if k.startswith('again-')])

    def test_a_code_the_source_says_is_not_replaced_by_a_kept_one(self):
        kept = ml.Kept(static_plugin.Folder(os.path.join(self.dir, 'x')), NOW.date())
        kept.put('codes', {'a': 'GBAAA0000002', 'b': 'GBAAA0000003'})
        tracks, whole = ml.MusicBrainz(Recorded()).with_codes([{'id': 'a', 'isrc': 'GBAAA0000001'}, {'id': 'b'}], kept)
        self.assertEqual((['GBAAA0000001', 'GBAAA0000003'], True), ([t['isrc'] for t in tracks], whole))

    def test_the_covers_are_written_a_few_at_a_time(self):
        self.addCleanup(setattr, ml, 'AT_ONCE', ml.AT_ONCE)
        ml.AT_ONCE = 1
        details = len(self.run_it('--only', 'song-covers', fail='work/')[2].asked_for) - 1
        # The song with the most pages first: it has no list. Then the time is over.
        self.run_it('--only', 'song-covers', last=details + 2)
        self.assertNotIn(mbid(90002), ' '.join(self.run_it('--only', 'song-covers')[2].asked_for), 'what has no list is remembered')
        self.assertEqual(['song-q11'], self.offered('song-covers'))

    def test_what_is_kept_is_not_trusted(self):
        os.makedirs(os.path.join(self.dir, 'soundtracks'))
        for strange in ('[]', '5', 'x', '{"film-q36479": 1, "game-q49740": ["2999-01-01", null], "a": ["yesterday", 1], "b": [], "c": [5, 5], "d": ["2026-12-21"]}'):
            with self.subTest(strange), open(os.path.join(self.dir, 'soundtracks', 'kept.json'), 'w') as f:
                f.write(strange)
            self.assertEqual(0, self.run_it('--only', 'soundtracks')[0])
            self.assertEqual(['film-q36479', 'game-q49740'], self.offered('soundtracks'))
            os.remove(os.path.join(self.dir, 'soundtracks', 'playlists.json'))

    def test_source_down_or_strange_the_last_good_files_stay(self):
        self.run_it()
        before = {p: self.offered(p) for p in ml.PLUGINS}
        for fail in ('series/', 'P406', 'P435', 'P434'):
            code, out, _ = self.run_it(fail=fail, now=NOW + datetime.timedelta(days=7))
            self.assertEqual(1, code, fail)
            self.assertIn('What was there stays', out)
            self.assertEqual(before, {p: self.offered(p) for p in ml.PLUGINS})
        later = NOW + datetime.timedelta(days=7 * next(i for i in range(4) if ml.Kept(static_plugin.Folder(self.dir), (NOW + datetime.timedelta(days=7 * i)).date()).due('film-q36479', type('F', (), {'playlists': {'film-q36479': 1}}))))
        for strange in ({}, {'releases': None}, {'releases': [{}]}, [], {'releases': [edition([recording(1, 'One', 'Carmen')])]}):
            with self.subTest(strange):
                self.run_it('--only', 'soundtracks', now=later, answers={'release/' + mbid(4001): strange})
                self.assertEqual(['Circle %d' % i for i in range(6)], [t['title'] for t in self.read('soundtracks', 'playlist', 'film-q36479.json')['tracks']])

    def test_one_address_that_leads_nowhere_is_not_a_source_that_is_down(self):
        code, out, _ = self.run_it(gone=(mbid(4001), mbid(90002)))
        self.assertEqual((0, ['game-q49740'], ['song-q11']), (code, self.offered('soundtracks'), self.offered('song-covers')), out)

    def test_too_busy_for_one_is_not_down_for_all(self):
        code, out, _ = self.run_it(busy=(mbid(4001), mbid(90002)))
        self.assertEqual((0, ['game-q49740'], ['song-q11']), (code, self.offered('soundtracks'), self.offered('song-covers')), out)
        self.assertIn(mbid(4001) + ': HTTP 503, left for the next run', out)
        self.run_it()
        self.assertEqual(['film-q36479', 'game-q49740'], self.offered('soundtracks'))

    def test_the_second_album_never_takes_the_place_of_one_that_was_not_answered(self):
        albums = {'release/' + mbid(4009): {'releases': [edition([recording(9900 + i, 'Other %d' % i, 'Elton') for i in range(6)])]}}
        table = Recorded.table

        def two(source, query):
            rows = table(source, query)
            return rows + [dict(rows[0], a=ws.ENTITY + 'Q9', pages=1, group=mbid(4009))] if 'P406' in query and 'Q11424' in query else rows

        self.addCleanup(setattr, Recorded, 'table', table)
        Recorded.table = two
        self.run_it('--only', 'soundtracks', busy=(mbid(4001),), answers=albums)
        self.assertEqual(['game-q49740'], self.offered('soundtracks'))
        self.run_it('--only', 'soundtracks', gone=(mbid(4001),), answers=albums)
        self.assertEqual('Other 0 - Elton', self.songs('soundtracks', 'film-q36479')[0], 'an address that leads nowhere is another matter')

    def test_three_in_a_row_and_it_is_down(self):
        code, out, source = self.run_it('--only', 'soundtracks', busy=('release-group',))
        self.assertEqual(1, code)
        self.assertEqual(3, sum('release-group' in a for a in source.asked_for))
        self.assertIn('What was there stays', out)

    def test_without_the_codes_the_songs_are_there(self):
        code, _, _ = self.run_it('--only', 'song-covers', busy=('rid:',))
        self.assertEqual((0, 12), (code, len(self.songs('song-covers', 'song-q11'))))

    def test_nothing_the_first_time(self):
        self.assertEqual(1, self.run_it(fail='e')[0])
        self.assertEqual([], os.listdir(self.dir))

    def test_the_site_takes_them(self):
        self.run_it()
        names = {p: {q['name'] for q in self.read(p, 'playlists.json')['playlists']} for p in ml.PLUGINS}
        self.assertIn('Hallelujah and its covers', names['song-covers'])
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = hosted.main(['x', '--data', self.dir, '--out', os.path.join(self.dir, 'site')], only_these(self, ml.PLUGINS))
        self.assertEqual((0, ''), (code, out.getvalue().split('::warning::')[0]))


if __name__ == '__main__':
    unittest.main()
