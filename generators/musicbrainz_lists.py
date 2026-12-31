#!/usr/bin/env python3
"""Playlists from MusicBrainz: song contests, soundtracks of films, series and games, songs with their covers.

    python3 generators/musicbrainz_lists.py --out data      # the three plugins, about half an hour the first time

MusicBrainz's core data is in the public domain (CC0): names, lengths, ISRC, what is on an album, which recording is of
which song. Its genres, tags and ratings are not, and nothing here asks for them. Which films and songs are known, and
how well, comes from Wikidata (CC0 too), by the number of Wikipedia pages.

Sources: MusicBrainz's web service, a request a second (docs/sources.md), and the Wikidata Query Service. An album or a song that has
its playlist, or that turned out to have none, is asked for again every four weeks: they hardly change. A plugin that takes longer than
--minutes stops there and goes on at the next run: every playlist is written as soon as it is made, and what the contests are made of is kept
in kept.json, beside the playlists and never published.
"""
import argparse
import datetime
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from static_plugin import Folder, NotThere, Source, SourceError, TimeUp, _read, _write, text  # noqa: E402
from wikidata_songs import ENTITY, ISRC, Wikidata, item, plain  # noqa: E402

API = 'https://musicbrainz.org/ws/2/'
MBID = re.compile(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}')
FROM = 'From MusicBrainz (public domain).'
WEEKS = 4
SAME_WEEK = 6  # days for which an answer about the contests is not asked again: a run that goes on where the last one stopped
AT_ONCE = 20   # songs whose covers are made, and written, together

EUROVISION = 'f582139f-c9c2-4382-bc7d-84178d3f5a67'  # a series of series: each country's entries
WINNERS = {
    'eurovision': 'feadcb25-cb02-476a-b37a-b51426d9a28a', 'sanremo': 'acd2102e-17c8-4c9c-a533-546f99a85f59',
    'melodifestivalen': '96f3e519-e66d-4652-8b73-abd5d5f5b6d7',
}
# A contest's yearly albums: the name, the series they are in, what their titles look like, and the first year whose albums hold the contest's songs alone.
ALBUMS = {
    'sanremo': ('Sanremo', 'b4b2ed2d-9c60-4dea-9a61-368dfd42d171', r'(?:Super |Speciale )?Sanremo(?: Compilation)? (\d{4})(?::.*)?', 2011),
    'melodifestivalen': ('Melodifestivalen', 'e2684369-d279-48e5-b549-72ff558776b4', r'Melodifestival(?:en)? (\d{4})', 2001),
}

KINDS = {'film': ('Q11424', 300), 'series': ('Q5398426', 100), 'game': ('Q7889', 100)}  # what Wikidata calls it, how many
MAX_SOUNDTRACK = 200

SONGS = 400          # that many of the best known songs are looked at
VERSIONS = (10, 40)  # at least, at most
KNOWN_PERFORMER = 5  # Wikipedia pages
# What a recording says of itself when it is not the plain one.
OTHER = re.compile(r'\b(live|remix(es)?|mix|demo|karaoke|instrumental|a ?cappella|acoustic|edit|rehearsal|session|excerpt|medley|commentary|radio|tv|bootleg|performance)\b', re.I)


class MusicBrainz:
    def __init__(self, source=None):
        # "Busy" is an everyday answer there: ask again, soon and more than once.
        self.source = source or Source(pause=1.1, tries=5, wait=3, most=60)
        self.failed = 0

    def get(self, path, **args):
        return self.source.json(API + path + '?' + urllib.parse.urlencode(dict(args, fmt='json')))

    def one(self, ask, *args):
        """What [ask] gives for one album or song of many, None when the source is too busy for it: the next is asked for. Three in a row, and it is down."""
        try:
            got = ask(*args)
        except NotThere:
            got = []
        except TimeUp:
            raise
        except SourceError as e:
            self.failed += 1
            if self.failed >= 3:
                raise
            print('%.60s: %s, left for the next run' % (args[0], e))
            return None
        self.failed = 0
        return got

    def insist(self, ask):
        """What [ask] gives, for lists made of all their answers or not at all: a source too busy for one is left alone for some minutes and asked again."""
        for rest in (120, 300, 600, None):
            try:
                return ask()
            except (NotThere, TimeUp):
                raise
            except SourceError as e:
                if rest is None or not self.source.has(rest):
                    raise
                print('%s: asked again in %d minutes' % (e, rest // 60))
                self.source.sleep(rest)

    def series(self, sid, what):
        """[(number, what is in it)] of a series: `recording`, `release-group` or `series`."""
        answer = self.get('series/' + sid, inc=what + '-rels' + (' artist-credits' if what == 'recording' else ''))
        return [(r.get('attribute-values', {}).get('number', ''), r[what.replace('-', '_')]) for r in answer['relations'] if r['target-type'] == what.replace('-', '_')]

    def album(self, group):
        """The songs of an album's first official edition that has them; [] when it is not an album."""
        answer = self.get('release', **{'release-group': group, 'inc': 'recordings artist-credits isrcs release-groups', 'limit': 100})
        editions = []
        for r in answer['releases']:
            songs = [s for s in (track(t['recording'], t.get('artist-credit'), t.get('title')) for m in r.get('media', []) for t in m.get('tracks', [])) if s]
            if r.get('status') == 'Official' and r['release-group'].get('primary-type') in ('Album', 'EP') and len(songs) >= 5:
                editions.append((r.get('date') or '9', r['id'], songs))
        return min(editions)[2] if editions else []

    def work(self, wid):
        return self.get('work/' + wid, inc='recording-rels artist-credits')['relations']

    def recordings(self, ids):
        return self.get('recording', query='rid:(%s)' % ' OR '.join(ids), limit=100)['recordings']

    def with_codes(self, tracks, kept):
        """
        The same tracks, with their ISRC where MusicBrainz has one and says it, and whether all could be asked for. A song is good without:
        when the source is too busy, or the time is up, the lists are made with the codes there are, and the next run asks for the others.
        """
        codes, whole = kept.codes(), True
        ids = sorted({t['id'] for t in tracks if 'isrc' not in t and t['id'] not in codes})
        try:
            for i in range(0, len(ids), 100):
                answer = self.one(self.recordings, ids[i:i + 100])
                whole = whole and answer is not None
                got = {r['id']: isrc(r) for r in answer or []}
                if any(got.values()):
                    codes.update({k: v for k, v in got.items() if v})
                    kept.put('codes', codes)
        except SourceError as e:
            whole = False
            print('::warning::some songs without their ISRC: %s' % e)
        return [dict(t, isrc=codes[t['id']]) if 'isrc' not in t and t['id'] in codes else t for t in tracks], whole


def isrc(recording):
    codes = sorted(c for c in (x['id'] if isinstance(x, dict) else x for x in recording.get('isrcs') or []) if ISRC.match(c))
    return codes[0] if codes else None


def latin(name, sort_name):
    """A name in another alphabet as the services write it mostly: MusicBrainz's sort name is always in Latin letters ("Milk and Honey", "Utada, Hikaru")."""
    if not sort_name or any('LATIN' in unicodedata.name(c, '') for c in name) or not any(c.isalpha() for c in name):
        return name
    return ' '.join(reversed(sort_name.split(', '))) if sort_name.count(', ') == 1 else sort_name


def track(recording, credit=None, title=None):
    """A recording as a song of a playlist; None when it is not one (a video, a silence, nobody's)."""
    names = [text(latin(c['name'], (c.get('artist') or {}).get('sort-name')), 200) for c in credit or recording.get('artist-credit') or []]
    title = text(title or recording['title'], 300)
    if recording.get('video') or not title or not names or not all(names) or title[0] == '[' or names[0][0] == '[' or not MBID.fullmatch(recording['id']):
        return None
    t = {'id': recording['id'], 'title': title, 'artists': names, 'url': 'https://musicbrainz.org/recording/' + recording['id']}
    if isinstance(recording.get('length'), int) and 0 < recording['length'] < 7_200_000:
        t['durationMs'] = recording['length']
    if isrc(recording):
        t['isrc'] = isrc(recording)
    return t


def once(tracks):
    """Each song once: the first of those with the same title and performer."""
    seen = {}
    for t in tracks:
        seen.setdefault((plain(t['title']) or t['title'], plain(t['artists'][0]) or t['artists'][0]), t)
    return list(seen.values())


class Kept:
    """
    What a plugin remembers from run to run, in <folder>/kept.json: answers of this week, for a run that goes on where the last one
    stopped, and what turned out to have no playlist. Not trusted, as all that is in the folder: only its dates and what [track] makes are used.
    """

    def __init__(self, folder, today):
        self.path, self.today = os.path.join(folder.path, 'kept.json'), today
        old = _read(self.path)
        self.all = {k: v for k, v in (old if isinstance(old, dict) else {}).items() if self._age(v) is not None and self._age(v) < 7 * WEEKS}

    def _age(self, entry):
        try:
            days = (self.today - datetime.date.fromisoformat(entry[0])).days
        except (TypeError, ValueError, KeyError, IndexError):
            return None
        return days if days >= 0 and len(entry) == 2 else None

    def put(self, key, value):
        self.all[key] = [self.today.isoformat(), value]
        _write(self.path, self.all)

    def begin(self):
        """From here on [ask] takes the answers of the last days. Until [end], however many weeks that takes, the next runs take those of this one too."""
        if 'since' not in self.all:
            self.all['since'] = [(self.today - datetime.timedelta(days=SAME_WEEK)).isoformat(), None]

    def end(self):
        """All that was asked for is here: the next week asks for it again."""
        self.all.pop('since', None)
        _write(self.path, self.all)

    def ask(self, key, ask):
        """What [ask] gives, or gave since [begin]."""
        if key not in self.all or self._age(self.all[key]) > self._age(self.all['since']):
            self.put(key, ask())
        return self.all[key][1]

    def again(self, pid, yes):
        """Whether this playlist is asked for at the next run too, whatever its week."""
        if yes:
            self.put('again-' + pid, None)
        elif self.all.pop('again-' + pid, None):
            _write(self.path, self.all)

    def codes(self):
        """The ISRC of the songs asked for so far, by the id of the recording."""
        codes = self.all['codes'][1] if 'codes' in self.all else None
        return {k: v for k, v in codes.items() if isinstance(v, str) and ISRC.match(v)} if isinstance(codes, dict) else {}

    def due(self, pid, folder):
        """Whether it is this playlist's week: one in WEEKS, always when there is none and nobody knows yet that there cannot be."""
        return 'again-' + pid in self.all or pid not in folder.playlists and pid not in self.all or zlib.crc32(pid.encode()) % WEEKS == self.today.toordinal() // 7 % WEEKS


def contests(mb, wikidata, folder, today):
    """Eurovision by year and by country, the yearly albums of Sanremo and Melodifestivalen, and the winners of each."""
    kept = Kept(folder, today)
    kept.begin()

    def ask(key, what):
        return kept.ask(key, lambda: mb.insist(what))

    def songs(sid):
        """[[number, song]] of a series."""
        return ask(sid, lambda: [[n, t] for n, r in mb.series(sid, 'recording') for t in [track(r)] if t])

    def named(sid, what, name):
        """[[id, name]] of what is in a series of series or of albums."""
        return ask(sid, lambda: [[s['id'], s[name]] for _, s in mb.series(sid, what)])

    winners = {k: sorted(songs(sid), key=lambda e: e[0], reverse=True) for k, sid in WINNERS.items()}
    won = {(n, plain(t['title'])) for n, t in winners['eurovision']}
    years, countries = {}, {}
    for sid, name in named(EUROVISION, 'series', 'name'):
        country = re.fullmatch(r'(.+) in the Eurovision Song Contest', name)
        for n, t in songs(sid) if country else ():
            if re.fullmatch(r'\d{4}', n):
                years.setdefault(n, []).append((country[1], t))
                countries.setdefault(country[1], []).append((n, t))
    if len(years) < 60:
        raise SourceError('only %d years of the Eurovision Song Contest' % len(years))
    lists = [('eurovision-winners', 'Eurovision winners', 'The songs that won the Eurovision Song Contest, the last one first. ' + FROM, [t for _, t in winners['eurovision']])]
    for y in sorted(years, reverse=True):
        songs = sorted(years[y], key=lambda e: ((y, plain(e[1]['title'])) not in won, e[0]))
        # 2020 had songs and no contest.
        about = 'the winner, then by country' if any(n == y for n, _ in won) else 'by country'
        lists.append(('eurovision-' + y, 'Eurovision ' + y, 'The songs of the Eurovision Song Contest of %s: %s, from A to Z. %s' % (y, about, FROM), [t for _, t in songs]))
    for c in sorted(countries):
        lists.append(('eurovision-' + re.sub(r'[^a-z]+', '-', c.lower()), 'Eurovision: ' + c, 'The songs of %s at the Eurovision Song Contest, the last one first. %s' % (c, FROM),
                      [t for _, t in sorted(countries[c], key=lambda e: e[0], reverse=True)]))
    for k, (name, sid, title, first) in ALBUMS.items():
        lists.append((k + '-winners', name + ' winners', 'The songs that won %s, the last one first. %s' % (name, FROM), [t for _, t in winners[k]]))
        albums = {}
        for gid, called in named(sid, 'release-group', 'title'):
            year = re.fullmatch(title, called)
            if year and int(year[1]) >= first:
                albums.setdefault(year[1], []).append(gid)
        for y in sorted(albums, reverse=True):
            lists.append(('%s-%s' % (k, y), '%s %s' % (name, y), 'The songs of %s of %s, from its albums. %s' % (name, y, FROM), [t for g in sorted(albums[y]) for t in ask(g, lambda g=g: mb.album(g))]))
    kept.end()
    coded = iter(mb.with_codes([t for *_, tracks in lists for t in tracks], kept)[0])
    lists = [(pid, name, about, once([next(coded) for _ in tracks])) for pid, name, about, tracks in lists]
    return [pid for pid, *_ in lists], ((pid, name, about, tracks, 5) for pid, name, about, tracks in lists)


def soundtracks(mb, wikidata, folder, today):
    """The album of the best known films, series and games that have one in both sources."""
    kept, lists = Kept(folder, today), []
    for kind, (q, many) in KINDS.items():
        works = {}
        for r in wikidata.rows('''SELECT ?f ?links ?name ?title ?day ?a ?pages ?group WHERE { ?f wdt:P406 ?a ; wdt:P31/wdt:P279* wd:%s ; wikibase:sitelinks ?links . ?a wdt:P436 ?group ; wikibase:sitelinks ?pages .
 FILTER(?links >= 5) OPTIONAL { ?f wdt:P577|wdt:P580 ?day } ?f rdfs:label ?name . FILTER(LANG(?name) IN ("en", "mul"))
 OPTIONAL { ?page schema:about ?f ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title } }''' % q):
            # The page's title when the label says something else: it is harder to change for fun.
            title = re.sub(r' \([^()]*\)$', '', r.get('title', r['name']))
            name = r['name'] if plain(r['name']) == plain(title) else title
            w = works.setdefault(item(r['f']), {'links': int(r['links']), 'name': name, 'years': set(), 'albums': set()})
            if re.match(r'\d{4}-', r.get('day', '')):
                w['years'].add(r['day'][:4])
            if MBID.fullmatch(r['group']):
                w['albums'].add((-int(r['pages']), int(item(r['a'])[1:]), r['group']))
        if not works:
            raise SourceError('no soundtrack at all for %s' % q)
        lists += [(kind, q, w) for q, w in sorted(works.items(), key=lambda e: (-e[1]['links'], int(e[0][1:])))[:many] if w['albums']]

    def made():
        for kind, q, w in lists:
            pid = '%s-%s' % (kind, q.lower())
            if not kept.due(pid, folder):
                continue
            year = min(w['years'], default='')
            name = w['name'] + {'film': ' (%s)' % year if year else '', 'series': ' (TV series)', 'game': ' (game)'}[kind]
            about = 'Music from the %s%s: its best known album. %s' % ({'series': 'TV series'}.get(kind, kind), ' of ' + year if year else '', FROM)
            tracks = []
            for _, _, group in sorted(w['albums'])[:3]:
                tracks = mb.one(mb.album, group)
                if tracks != []:
                    break
            # Not answered: the second best album would take the place of the first.
            if tracks is None:
                continue
            if tracks == []:
                kept.put(pid, None)
                continue
            yield pid, name, about, once(tracks)[:MAX_SOUNDTRACK], 5
    return ['%s-%s' % (kind, q.lower()) for kind, q, _ in lists], made()


def covers(mb, wikidata, folder, today):
    """A well known song by who made it, then by everybody else who recorded it, the best known performer first."""
    works = wikidata.table('P435', 15)
    songs = sorted(works, key=lambda s: (-works[s][0], int(s[1:])))[:SONGS]
    known = wikidata.details(songs)
    # Nor a song everybody sang and nobody made: whose recording comes first would be anybody's guess.
    songs = [s for s in songs if s in known and s in wikidata.sure and len(works[s][1]) == 1 and MBID.fullmatch(min(works[s][1]))]
    kept = Kept(folder, today)
    due = [s for s in songs if kept.due('song-' + s.lower(), folder)]

    def made():
        # A few at a time, each written before the next are asked for.
        for i in range(0, len(due), AT_ONCE):
            yield from covers_of(due[i:i + AT_ONCE], works, known, mb, wikidata, kept)
    return ['song-' + s.lower() for s in songs], made()


def covers_of(songs, works, known, mb, wikidata, kept):
    found, people = {}, set()
    for s in songs:
        performed = mb.one(mb.work, min(works[s][1]))
        if performed is None:
            continue
        found[s] = {}
        for r in performed:
            rec = r.get('recording') or {}
            t = track(rec) if r['type'] == 'performance' and set(r['attributes']) <= {'cover'} and not OTHER.search(rec['disambiguation'] + ' ' + rec['title']) else None
            if t:
                who = rec['artist-credit'][0]['artist']['id']
                # Of each performer the recording with the song's own name, and of these always the same one.
                old = found[s].get(who)
                rank = (len(rec['artist-credit']) > 1, plain(t['title']) != plain(known[s]['title']), bool(rec['disambiguation']), r.get('begin') or '9', t['id'])
                if not old or rank < old[0]:
                    found[s][who] = (rank, t)
        people |= set(found[s])
    pages = {}
    ids = sorted(p for p in people if MBID.fullmatch(p))
    for i in range(0, len(ids), 300):
        for r in wikidata.rows('SELECT ?m ?links WHERE { VALUES ?m { %s } ?a wdt:P434 ?m ; wikibase:sitelinks ?links }' % ' '.join('"%s"' % x for x in ids[i:i + 300])):
            pages[r['m']] = max(int(r['links']), pages.get(r['m'], 0))
    lists = []
    for s, by in found.items():
        first = [plain(a) for a in known[s]['artists']]
        ranked = sorted(((plain(t['artists'][0]) not in first, -pages.get(who, 0), t['id'], t) for who, (_, t) in by.items()
                         if plain(t['artists'][0]) in first or pages.get(who, 0) >= KNOWN_PERFORMER), key=lambda e: e[:3])
        tracks = [t for *_, t in ranked][:VERSIONS[1]]
        # Without the recording everybody means it would be a list of copies.
        if ranked and not ranked[0][0] and len(tracks) >= VERSIONS[0]:
            lists.append(('song-' + s.lower(), known[s], tracks))
        else:
            kept.put('song-' + s.lower(), None)
    coded, whole = mb.with_codes([t for *_, tracks in lists for t in tracks], kept)
    coded = iter(coded)
    for pid, t, tracks in lists:
        kept.again(pid, not whole)
        yield (pid, '%s and its covers' % t['title'], '%s by %s, then by %d others, the best known first. From MusicBrainz and Wikidata (public domain).'
               % (t['title'], ', '.join(t['artists']), len(tracks) - 1), [next(coded) for _ in tracks], VERSIONS[0])


PLUGINS = {'song-contests': contests, 'soundtracks': soundtracks, 'song-covers': covers}


def main(argv, mb=None, wikidata=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', required=True, help='folder with a folder per plugin; the last good files are read from it')
    ap.add_argument('--only', choices=sorted(PLUGINS))
    ap.add_argument('--accept-losses', action='store_true', help='take playlists that lost many songs too: after a change of the rules here, for example')
    ap.add_argument('--minutes', type=float, default=600, help='for each plugin')
    args = ap.parse_args(argv[1:])
    now = now or datetime.datetime.now(datetime.timezone.utc)
    mb, wikidata = mb or MusicBrainz(), wikidata or Wikidata()
    bad = 0
    for plugin, lists_of in PLUGINS.items():
        if args.only not in (None, plugin):
            continue
        folder = Folder(os.path.join(args.out, plugin))
        order = {}
        for source in {id(s): s for s in (mb.source, wikidata.source)}.values():
            source.give(args.minutes)
        try:
            pids, lists = lists_of(mb, wikidata, folder, now.date())
            order = {pid: i for i, pid in enumerate(pids)}
            for pid, name, about, tracks, at_least in lists:
                folder.put(pid, name, about, tracks, at_least=at_least, may_lose=1 if args.accept_losses else 0.25)
        except TimeUp as e:
            # Not red: what was made is written, and the next run goes on from here.
            print('::warning::%s: %s, the rest at the next run.' % (plugin, e))
        except (SourceError, KeyError, TypeError, ValueError, AttributeError) as e:
            print('%s: %s: %s. What was there stays.' % (plugin, type(e).__name__, e))
            bad += 1
        if folder.playlists:
            folder.finish(lambda p: order.get(p['id'], len(order)), now)
        print('%s: %d playlists made, %d offered, %d without a list, %d requests' % (
            plugin, folder.written, len(folder.playlists), sum(p not in folder.playlists for p in order), mb.source.asked + wikidata.source.asked))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
