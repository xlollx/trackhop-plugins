"""The generators, on recorded answers: no request leaves this computer.

    python3 -m unittest discover -s tests

fixtures/sources/wikidata.json: facts of twelve songs, in the form Wikidata's query service gives them, cut
down by hand (Wikidata's data is public domain, CC0).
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
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
sys.path.insert(0, os.path.join(ROOT, 'generators'))

import conformance  # noqa: E402
import hosted  # noqa: E402
import musicbrainz_lists as ml  # noqa: E402
import static_plugin  # noqa: E402
import wikidata_songs as ws  # noqa: E402

NOW = datetime.datetime(2026, 12, 22, 3, 0, tzinfo=datetime.timezone.utc)


def quiet(f, *args, **kw):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        return f(*args, **kw), out.getvalue()


def song(n, artist='Someone'):
    return {'id': 'Q%d' % n, 'title': 'Song %d' % n, 'artists': ['%s %d' % (artist, n)]}


class Folders(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.log = []

    def folder(self):
        return static_plugin.Folder(self.dir, self.log.append)

    def first(self, n=20):
        f = self.folder()
        f.put('a', 'A', 'About A', [song(i) for i in range(n)])
        f.finish(now=NOW)

    def test_an_empty_a_short_and_a_strange_answer_leave_the_last_good_file(self):
        self.first()
        for tracks in ([], [song(1)], [song(i) for i in range(100, 120)]):
            f = self.folder()
            self.assertFalse(f.put('a', 'A', 'About A', tracks))
            f.finish(now=NOW + datetime.timedelta(days=7))
            again = self.folder()
            self.assertEqual(20, len(again.tracks('a')))
            self.assertEqual(['a'], list(again.playlists))
            self.assertEqual('2026-12-22T03:00:00Z', again.updated, 'nothing new: not newer')
        self.assertEqual(3, len(self.log))

    def test_a_playlist_not_made_this_time_stays_offered(self):
        self.first()
        f = self.folder()
        f.put('b', 'B', None, [song(i) for i in range(50, 70)])
        f.finish(now=NOW)
        self.assertEqual({'a', 'b'}, set(self.folder().playlists))

    def test_nothing_at_all_is_an_error_and_writes_nothing(self):
        with self.assertRaises(static_plugin.SourceError):
            self.folder().finish()
        self.assertEqual([], os.listdir(self.dir))

    def test_a_short_new_playlist_is_not_offered(self):
        f = self.folder()
        self.assertFalse(f.put('a', 'A', None, [song(1)]))
        self.assertEqual({}, f.playlists)

    def test_what_is_in_the_folder_is_not_trusted(self):
        self.first()
        path = os.path.join(self.dir, 'playlists.json')
        with open(path, encoding='utf-8') as f:
            good = json.load(f)
        strange = [dict(good['playlists'][0], id=i) for i in ('../../x', 'a\n', 5, None, ['a'])] + ['a', None, 7]
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(dict(good, playlists=strange + good['playlists']), f)
        self.assertEqual(['a'], list(self.folder().playlists))
        for other in ([], 'x', {'playlists': 5}, {'playlists': {'a': 1}}):
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(other, f)
            self.assertEqual([], list(self.folder().playlists))

    def test_a_link_in_the_folder_stops_it(self):
        self.first()
        for name in ('playlist', 'playlists.json', os.path.join('playlist', 'a.json')):
            with self.subTest(name), tempfile.TemporaryDirectory() as other:
                path = os.path.join(self.dir, name)
                shutil.move(path, os.path.join(other, 'x'))
                os.symlink(os.path.join(other, 'x'), path)
                with self.assertRaisesRegex(ValueError, 'a link'):
                    self.folder()
                os.remove(path)
                shutil.move(os.path.join(other, 'x'), path)

    def test_an_id_is_never_a_path(self):
        for bad in ('../x', 'a/b', '', 'A', '.hidden', 'a\n'):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.folder().put(bad, 'A', None, [song(i) for i in range(20)])


class Sources(unittest.TestCase):
    def ask(self, *answers, tries=4):
        waits, left = [], list(answers)

        def opener(req, timeout):
            self.assertIn('static-plugin-generator/', req.get_header('User-agent'))
            a = left.pop(0)
            if isinstance(a, Exception):
                raise a
            return io.BytesIO(a)

        s = static_plugin.Source(pause=1, tries=tries, opener=opener, sleep=waits.append)
        try:
            return s.json('https://source.example.org/x'), waits
        except static_plugin.SourceError as e:
            return e, waits

    @staticmethod
    def http(code, headers=None):
        return urllib.error.HTTPError('https://source.example.org/x', code, '', headers or {}, None)

    def test_tries_again_as_long_as_the_source_asks(self):
        self.assertEqual(({'a': 1}, [1, 40, 120]), self.ask(self.http(429, {'Retry-After': '40'}), self.http(503), b'{"a": 1}'))

    def test_a_busy_source_is_given_longer_each_time(self):
        busy = [self.http(503, {'Retry-After': '1'})] * 4
        self.assertEqual([1, 15, 45, 135], self.ask(*busy)[1])
        self.assertEqual(300, self.ask(*busy, self.http(503), b'{}', tries=6)[1][-1], 'and no more than five minutes')

    def test_the_runs_own_time_ends_a_wait_before_it_begins(self):
        now, asked = [0], []

        def opener(req, timeout):
            asked.append(now[0])
            raise self.http(503)

        s = static_plugin.Source(pause=1, tries=9, wait=5, most=60, opener=opener, sleep=lambda n: now.__setitem__(0, now[0] + n), clock=lambda: now[0])
        s.give(3)
        with self.assertRaisesRegex(static_plugin.TimeUp, 'the time is up .HTTP 503.'):
            s.json('https://source.example.org/x')
        self.assertEqual([1, 16, 61, 121], asked, 'a minute at most between two; the next would be past the three minutes')
        now[0] = 180
        with self.assertRaises(static_plugin.TimeUp):
            s.json('https://source.example.org/x')
        self.assertEqual(4, len(asked))

    def test_an_answer_that_drips_is_given_up(self):
        clock = iter(range(0, 10_000, 30))
        s = static_plugin.Source(timeout=70, tries=1, opener=lambda req, timeout: io.BytesIO(b' ' * 10_000_000), sleep=lambda n: None, clock=lambda: next(clock))
        with self.assertRaisesRegex(static_plugin.SourceError, 'too slow'):
            s.json('https://source.example.org/x')

    def test_a_cut_answer_is_no_answer(self):
        got, _ = self.ask(b'{"results": [1, 2', b'{"results": []}')
        self.assertEqual({'results': []}, got)

    def test_what_is_not_there_is_not_a_source_that_is_down(self):
        self.assertIsInstance(self.ask(self.http(404))[0], static_plugin.NotThere)
        self.assertNotIsInstance(self.ask(self.http(503), tries=1)[0], static_plugin.NotThere)

    def test_a_no_is_not_asked_again(self):
        got, waits = self.ask(self.http(403))
        self.assertIsInstance(got, static_plugin.SourceError)
        self.assertEqual(1, len(waits))


class Recorded(static_plugin.Source):
    """Wikidata with the twelve songs of the fixture, and as many made up ones as a list needs."""

    def __init__(self, fail=None):
        super().__init__(sleep=lambda s: None)
        with open(os.path.join(HERE, 'fixtures', 'sources', 'wikidata.json'), encoding='utf-8') as f:
            self.songs = json.load(f)
        for n in range(900001, 900041):
            self.songs['Q%d' % n] = {'links': 9, 'P577': ['1984-05-01T00:00:00Z'], 'P136': ['Q37073'], 'P407': ['Q652'],
                                     'facts': [['label:en', 'Made up %d' % n], ['artist:en', 'Singer %d' % n, 'Q%d' % (n + 1000), 5]]}
        self.fail = fail
        self.queries = []
        # Where performers are from, and where those with two countries were born. The made up ones are Italian.
        self.homes = {'Q3659520': [], 'Q310012': ['Q38'], 'Q1744': ['Q30'], 'Q2561526': ['Q30', 'Q38'], 'Q185147': ['Q34', 'Q38', 'http://www.wikidata.org/.well-known/genid/1']}
        self.born = {'Q2561526': ['Q30'], 'Q185147': ['Q145']}

    def json(self, url, data=None, headers=None):
        query = urllib.parse.parse_qs(data.decode())['query'][0]
        self.queries.append(query)
        if self.fail and self.fail in query:
            raise static_plugin.SourceError('HTTP 503')
        rows = []
        uri = lambda q: q if q.startswith('http') else ws.ENTITY + q  # noqa: E731
        makers = {s: [f[2] for f in x['facts'] if f[0] == 'artist:en'] for s, x in self.songs.items()}
        table = re.search(r'wdt:P31 wd:(Q\d+) .*links >= (\d+).*(?:wdt:|p:)(P\d+)(?: \?v|/psv)', query)
        home = re.search(r'wdt:P31 wd:(Q\d+) .*links >= (\d+).*wdt:P27\|wdt:P495 \?c', query)
        some = re.search(r'VALUES \?s \{ (.*?) \} \?s wdt:(P\d+) \?v', query)
        if table or home:
            kind, least = (table or home).group(1), int((table or home).group(2))
            for s, x in self.songs.items():
                if (kind == 'Q134556' or int(s[1:]) > 900000) and x['links'] >= least:
                    if home:
                        rows += [{'p': ws.ENTITY + p, 'c': uri(c)} for p in makers[s] for c in self.homes.get(p, ['Q38'] if int(p[1:]) > 900000 else [])]
                        continue
                    prop = table.group(3)
                    found = makers[s] if prop == 'P175' else x[prop]
                    if 'timePrecision 11' in query:
                        found = [v for v in found if v not in x.get('month', [])]
                    if 'VALUES ?v' in query:
                        found = [v for v in found if 'wd:%s ' % v in query]
                    rows += [{'s': ws.ENTITY + s, 'links': str(x['links']), 'v': v if prop == 'P577' else ws.ENTITY + v} for v in found]
        elif 'wdt:P19/wdt:P17' in query:
            rows = [{'p': ws.ENTITY + p, 'c': ws.ENTITY + c} for p in re.findall(r'wd:(Q\d+)', query) for c in self.born.get(p, [])]
        elif some:
            rows = [{'s': ws.ENTITY + s, 'v': v} for s in re.findall(r'wd:(Q\d+)', some.group(1)) for v in self.songs[s][some.group(2)]]
        else:
            for s in re.findall(r'wd:(Q\d+)', query):
                for k, v, *who in self.songs[s]['facts']:
                    rows.append(dict({'s': ws.ENTITY + s, 'k': k, 'v': v}, **({'p': ws.ENTITY + who[0], 'n': str(who[1])} if who else {})))
        return {'results': {'bindings': [{k: {'type': 'literal', 'value': v} for k, v in r.items()} for r in rows]}}


def only_these(test, plugins):
    """A copy of the list with the plugins one generator makes, for tools/hosted.py."""
    root = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, root)
    os.mkdir(os.path.join(root, 'plugins'))
    for p in plugins:
        shutil.copy(os.path.join(ROOT, 'plugins', 'org.trackhop.%s.json' % p), os.path.join(root, 'plugins'))
    return root


class Songs(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def run_it(self, now=NOW, songs=None, **kw):
        source = Recorded(**kw)
        source.songs.update(songs or {})
        code, out = quiet(ws.main, ['x', '--out', self.dir], ws.Wikidata(source), now)
        return code, out, source

    def playlist(self, plugin, pid):
        with open(os.path.join(self.dir, plugin, 'playlist', pid + '.json'), encoding='utf-8') as f:
            return json.load(f)

    def titles(self, plugin, pid):
        return ['%s - %s' % (t['title'], ', '.join(t['artists'])) for t in self.playlist(plugin, pid)['tracks'] if not t['title'].startswith('Made up')]

    def test_the_lists(self):
        code, out, _ = self.run_it()
        self.assertEqual(0, code, out)
        eighties = self.titles('songs-by-year', 'year-1984')
        self.assertEqual('Last Christmas - Wham!', eighties[0], 'the best known first')
        self.assertIn('Like a Virgin - Madonna', eighties)
        self.assertNotIn('Someone Else - Madonna', eighties, 'first published in 1983, again in 1984')
        self.assertEqual(['Nel blu dipinto di blu - Domenico Modugno'], self.titles('songs-by-genre', 'language-italian'),
                         'not the march of 1935, nor the song in two languages')
        with open(os.path.join(self.dir, 'songs-by-year', 'playlists.json'), encoding='utf-8') as f:
            offered = json.load(f)
        self.assertEqual(['year-1984', 'decade-1980s'], [p['id'] for p in offered['playlists']], 'a year with a few songs is not a playlist')

    def test_who_made_it(self):
        self.run_it()
        all_of_them = self.titles('songs-by-year', 'decade-1980s')
        self.assertIn('The Final Countdown - Europe', all_of_them, 'the ones the description names, not who sang it later')
        self.assertIn('Easy Lover - Philip Bailey, Phil Collins', all_of_them, 'in its order')
        self.assertIn('I Was Made for Lovin’ You - Kiss', all_of_them, 'the title of the page, not a label somebody changed')

    @staticmethod
    def made_up(first, count, **facts):
        """As many songs as a list needs, each by somebody else."""
        return {'Q%d' % n: dict({'links': 9, 'P577': ['1990-01-02T00:00:00Z'], 'P136': ['Q37073'], 'P407': ['Q1860'],
                                 'facts': [['label:en', 'Song %d' % n], ['artist:en', 'Singer %d' % n, 'Q%d' % (n + 1000), 5]]}, **facts) for n in range(first, first + count)}

    def test_countries(self):
        self.run_it()
        italy = self.titles('songs-by-country', 'country-italy')
        self.assertEqual(['The Final Countdown - Europe', 'Nel blu dipinto di blu - Domenico Modugno'], italy,
                         'with two countries and born in a third: of both. Born in one of them: of that one alone')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'songs-by-country', 'playlist', 'country-sweden.json')), 'a few songs are not a list')

    def test_days(self):
        spring = datetime.datetime(2027, 4, 27, 3, 0, tzinfo=datetime.timezone.utc)
        later = self.made_up(910001, 20, P577=['1999-05-08T00:00:00Z'])
        again = self.made_up(920001, 20, P577=['1970-01-01T00:00:00Z', '2001-05-01T00:00:00Z'], month=['1970-01-01T00:00:00Z'])
        self.run_it(now=spring, songs=dict(later, **again))
        with open(os.path.join(self.dir, 'on-this-day', 'playlists.json'), encoding='utf-8') as f:
            self.assertEqual([('this-week', 'This week in music'), ('day-05-01', '1 May'), ('day-05-08', '8 May')], [(p['id'], p['name']) for p in json.load(f)['playlists']], 'from today on')
        day = self.playlist('on-this-day', 'day-05-01')
        self.assertEqual(30, len(day['tracks']))
        self.assertFalse([t for t in day['tracks'] if t['title'].startswith('Song 92')], 'known since 1970: 2001 is when it came out again')
        self.assertIn('27 April to 3 May', self.playlist('on-this-day', 'this-week')['playlist']['description'])
        # A week later all of its songs are others, and that is right for this one.
        self.run_it(now=spring + datetime.timedelta(days=7), songs=dict(later, **again))
        self.assertEqual(20, sum(t['title'].startswith('Song 91') for t in self.playlist('on-this-day', 'this-week')['tracks']))

    def test_the_29th_of_february_has_its_list_every_year(self):
        for year in (2027, 2028):
            lists = ws.by_day(ws.Wikidata(Recorded()), datetime.datetime(year, 1, 5))
            ids = [pid for pid, *_ in lists]
            self.assertEqual((367, 367, 1), (len(ids), len(set(ids)), ids.count('day-02-29')), year)

    def test_christmas_songs_are_those_somebody_made(self):
        carols = self.made_up(930001, 5, links=90, P136=['Q503354'], facts=[['label:en', 'Silent Night'], ['artist:en', 'One', 'Q11', 9], ['artist:en', 'Two', 'Q12', 8]])
        self.run_it(songs=dict(self.made_up(910001, 30, P136=['Q1443316'], P577=['1960-12-01T00:00:00Z']), **carols))
        songs = [t['title'] for t in self.playlist('songs-by-genre', 'christmas')['tracks']]
        self.assertEqual((30, False), (len(songs), 'Silent Night' in songs))
        self.assertEqual(songs, [t['title'] for t in self.playlist('songs-by-genre', 'christmas-classics')['tracks']])

    def test_at_most_a_few_of_each_artist(self):
        tracks = {'Q%d' % n: {'id': 'Q%d' % n, 'title': 'T%d' % n, 'artists': ['Queen' if n < 50 else 'A%d' % n]} for n in range(1, 100)}
        got = ws.chosen(list(tracks), tracks, set(), 20)
        self.assertEqual(20, len(got))
        self.assertEqual(ws.PER_ARTIST, sum(t['artists'] == ['Queen'] for t in got))

    def test_a_song_at_the_edge_does_not_come_and_go(self):
        tracks = {'Q%d' % n: song(n) for n in range(1, 40)}
        before = {t['id'] for t in ws.chosen(list(tracks), tracks, set(), 20)}
        moved = ['Q22', 'Q21'] + ['Q%d' % n for n in range(1, 40) if n not in (21, 22)]
        after = {t['id'] for t in ws.chosen(moved, tracks, before, 20)}
        self.assertEqual(before, after)

    def test_the_same_songs_make_the_same_files(self):
        self.run_it()
        before = self.playlist('songs-by-year', 'year-1984')
        self.run_it(now=NOW + datetime.timedelta(days=7))
        self.assertEqual(before, self.playlist('songs-by-year', 'year-1984'))

    def test_source_down_the_last_good_files_stay(self):
        self.run_it()
        before = {p: self.read_all(p) for p in ws.PLUGINS}
        for fail in ('wdt:P577', 'rdfs:label', 'wdt:'):
            with self.subTest(fail):
                code, out, _ = self.run_it(fail=fail)
                self.assertEqual(1, code)
                self.assertIn('What was there stays', out)
                self.assertEqual(before, {p: self.read_all(p) for p in ws.PLUGINS})

    def test_answers_that_make_no_sense_are_a_source_that_is_down(self):
        self.run_it()
        before = {p: self.read_all(p) for p in ws.PLUGINS}
        uri = ws.ENTITY + 'Q1'
        for rows in ([], [{'s': uri, 'v': 'x'}], [{'s': uri, 'links': 'many', 'v': 'x'}], [{'s': 'https://evil.example.org/Q1', 'links': '9', 'v': 'x'}], 'text', None):
            with self.subTest(rows):
                source = Recorded()
                source.json = lambda *a, **kw: {'results': {'bindings': [{k: {'value': v} for k, v in r.items()} for r in rows] if isinstance(rows, list) else rows}}
                code, out = quiet(ws.main, ['x', '--out', self.dir], ws.Wikidata(source), NOW)
                self.assertEqual(1, code)
                self.assertEqual(len(ws.PLUGINS), out.count('What was there stays'), 'each plugin says it')
                self.assertEqual(before, {p: self.read_all(p) for p in ws.PLUGINS})

    def test_a_third_of_the_songs_missing_is_not_believed_unless_somebody_says_so(self):
        self.run_it()
        source = Recorded()
        for n in range(900001, 900016):
            del source.songs['Q%d' % n]
        before = self.playlist('songs-by-year', 'year-1984')
        _, out = quiet(ws.main, ['x', '--out', self.dir], ws.Wikidata(source), NOW)
        self.assertIn('year-1984: 15 of its', out)
        self.assertEqual(before, self.playlist('songs-by-year', 'year-1984'))
        quiet(ws.main, ['x', '--out', self.dir, '--accept-losses'], ws.Wikidata(source), NOW)
        self.assertEqual(len(before['tracks']) - 15, len(self.playlist('songs-by-year', 'year-1984')['tracks']))

    def test_one_plugin_down_the_other_new(self):
        self.run_it()
        code, _, _ = self.run_it(now=NOW + datetime.timedelta(days=7), fail='wdt:P136')
        self.assertEqual(1, code)
        self.assertIn(b'2026-12-29', self.read_all('songs-by-year')['playlists.json'])
        self.assertIn(b'2026-12-22', self.read_all('songs-by-genre')['playlists.json'])
        # The one that has waited for longest comes first, so that a time too short for all is not always short for the same.
        out = self.run_it(now=NOW + datetime.timedelta(days=14))[1]
        self.assertEqual('songs-by-genre', re.findall(r'(?m)^([a-z-]+): \d+ playlists made', out)[0])

    def test_source_down_the_first_time_nothing_is_offered(self):
        code, _, _ = self.run_it(fail='wdt:')
        self.assertEqual(1, code)
        self.assertEqual([], os.listdir(self.dir))

    def read_all(self, plugin):
        base = os.path.join(self.dir, plugin)
        found = {}
        for where, _, names in os.walk(base):
            for n in names:
                with open(os.path.join(where, n), 'rb') as f:
                    found[os.path.relpath(os.path.join(where, n), base)] = f.read()
        return found

    def test_the_site_takes_them_and_refuses_a_broken_one(self):
        self.run_it()
        site = os.path.join(self.dir, 'site')
        root = only_these(self, ws.PLUGINS)
        code, out = quiet(hosted.main, ['x', '--data', self.dir, '--out', site], root)
        self.assertEqual((0, ''), (code, out.split('::warning::')[0]))
        with open(os.path.join(site, 'data', 'songs-by-year', 'manifest.json'), encoding='utf-8') as f:
            self.assertEqual('org.trackhop.songs-by-year', json.load(f)['id'])
        path = os.path.join(self.dir, 'songs-by-year', 'playlist', 'decade-1980s.json')
        with open(path, encoding='utf-8') as f:
            good = f.read()
        # One that has no files yet stops the site, and not what Data keeps of the others.
        new = only_these(self, [*ws.PLUGINS, 'soundtracks'])
        self.assertEqual(1, quiet(hosted.main, ['x', '--data', self.dir, '--out', site], new)[0])
        code, out = quiet(hosted.main, ['x', '--data', self.dir, '--out', site, '--made'], new)
        self.assertEqual((0, True), (code, 'org.trackhop.soundtracks: no playlist yet' in out))
        for why, bad in (('empty', json.dumps(dict(json.loads(good), tracks=[]))), ('cut', good[:200]), ('gone', None)):
            with self.subTest(why):
                os.remove(path)
                if bad is not None:
                    with open(path, 'w', encoding='utf-8') as f:
                        f.write(bad)
                other = os.path.join(self.dir, 'site-' + why)
                code, out = quiet(hosted.main, ['x', '--data', self.dir, '--out', other], root)
                self.assertEqual(1, code)
                self.assertIn('org.trackhop.songs-by-year: playlist/decade-1980s.json', out)
                self.assertFalse(os.path.exists(other), 'nothing half published')
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(good)

    def test_hosted_plugins_are_the_ones_the_generators_make(self):
        bases = {m['web']['base'] for m in hosted.build_index.load(os.path.join(ROOT, 'plugins'))[0] if m['web'].get('base', '').startswith(conformance.HOSTED)}
        self.assertEqual({hosted.PREFIX + p for p in [*ws.PLUGINS, *ml.PLUGINS]}, bases)


if __name__ == '__main__':
    unittest.main()
