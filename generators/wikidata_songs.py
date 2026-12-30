#!/usr/bin/env python3
"""Playlists of songs from Wikidata: by year and decade, by genre and language, by country, by day of the year.

    python3 generators/wikidata_songs.py --out data          # every plugin here, about twenty minutes

Wikidata's data is in the public domain (CC0). "Best known" is one plain measure: in how many languages
Wikipedia has a page about the song. Nobody's chart, no opinion, no listening data.

Source: the Wikidata Query Service, about 300 questions a week, one after the other (docs/sources.md).
"""
import argparse
import datetime
import os
import re
import sys
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from static_plugin import Folder, Source, SourceError, TimeUp, text  # noqa: E402

SPARQL = 'https://query.wikidata.org/sparql'
ENTITY = 'http://www.wikidata.org/entity/'
# Song, single, music track with vocals, instrumental single, audio track. Albums are none of these.
KINDS = ('Q7366', 'Q134556', 'Q105543609', 'Q55850593', 'Q7302866')
SIZE = 100
PER_ARTIST = 5     # else a decade is Queen, Madonna and Michael Jackson
FIRST_YEAR = 1956  # before, too few songs have their year in Wikidata
MAX_ARTISTS = 3    # more: usually everybody who ever sang it, not who made it
NEW_ENOUGH = 1950  # for languages: before, many of the songs with a page are marches and anthems
LABELS = ('en', 'mul', 'de', 'fr', 'es', 'it', 'nl', 'sv', 'pl', 'pt')
ISRC = re.compile(r'^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$')

GENRES = {
    'alternative-rock': ('Alternative rock', 'Q11366'), 'blues': ('Blues', 'Q9759'), 'blues-rock': ('Blues rock', 'Q193355'),
    'chanson': ('Chanson', 'Q1062400'), 'country': ('Country', 'Q83440'), 'dance-pop': ('Dance-pop', 'Q211756'),
    'disco': ('Disco', 'Q58339'), 'electropop': ('Electropop', 'Q188450'), 'eurodance': ('Eurodance', 'Q216961'),
    'folk-rock': ('Folk rock', 'Q186472'), 'funk': ('Funk', 'Q164444'), 'glam-rock': ('Glam rock', 'Q76092'), 'grunge': ('Grunge', 'Q11365'),
    'hard-rock': ('Hard rock', 'Q83270'), 'heavy-metal': ('Heavy metal', 'Q38848'), 'hip-hop': ('Hip-hop', 'Q11401'),
    'house': ('House', 'Q20502'), 'indie-rock': ('Indie rock', 'Q183504'), 'j-pop': ('J-pop', 'Q131578'), 'jazz': ('Jazz', 'Q8341'),
    'k-pop': ('K-pop', 'Q213665'), 'latin-pop': ('Latin pop', 'Q547137'), 'new-wave': ('New wave', 'Q187760'), 'nu-metal': ('Nu metal', 'Q263734'),
    'pop': ('Pop', 'Q37073'), 'pop-punk': ('Pop-punk', 'Q487914'), 'progressive-rock': ('Progressive rock', 'Q49451'),
    'psychedelic-rock': ('Psychedelic rock', 'Q206159'), 'reggae': ('Reggae', 'Q9794'), 'reggaeton': ('Reggaeton', 'Q202930'),
    'rnb': ('Contemporary R&B', 'Q850412'), 'rock': ('Rock', 'Q11399'), 'rock-and-roll': ('Rock and roll', 'Q7749'), 'soft-rock': ('Soft rock', 'Q217191'),
    'soul': ('Soul', 'Q131272'), 'synth-pop': ('Synth-pop', 'Q1298934'), 'thrash-metal': ('Thrash metal', 'Q483352'), 'trap': ('Trap', 'Q2913982'),
}
LANGUAGES = {
    'dutch': ('Dutch', 'Q7411'), 'finnish': ('Finnish', 'Q1412'), 'french': ('French', 'Q150'), 'german': ('German', 'Q188'),
    'hebrew': ('Hebrew', 'Q9288'), 'hindi': ('Hindi', 'Q1568'), 'italian': ('Italian', 'Q652'), 'japanese': ('Japanese', 'Q5287'),
    'korean': ('Korean', 'Q9176'), 'portuguese': ('Portuguese', 'Q5146', 'Q750553'), 'russian': ('Russian', 'Q7737'),
    'spanish': ('Spanish', 'Q1321'), 'swedish': ('Swedish', 'Q9027'), 'turkish': ('Turkish', 'Q256'),
}
# With the states and the parts Wikidata names in their place. A place is here when it has 20 songs.
COUNTRIES = {
    'albania': ('Albania', 'Q222'), 'argentina': ('Argentina', 'Q414'), 'armenia': ('Armenia', 'Q399'), 'australia': ('Australia', 'Q408'),
    'austria': ('Austria', 'Q40'), 'azerbaijan': ('Azerbaijan', 'Q227'), 'belarus': ('Belarus', 'Q184'),
    'belgium': ('Belgium', 'Q31'), 'brazil': ('Brazil', 'Q155'), 'bulgaria': ('Bulgaria', 'Q219'), 'canada': ('Canada', 'Q16'),
    'chile': ('Chile', 'Q298'), 'china': ('China', 'Q148'), 'colombia': ('Colombia', 'Q739'),
    'croatia': ('Croatia', 'Q224'), 'cuba': ('Cuba', 'Q241'), 'cyprus': ('Cyprus', 'Q229'),
    'czechia': ('Czechia', 'Q213', 'Q33946'), 'denmark': ('Denmark', 'Q35', 'Q756617'), 'dominican-republic': ('the Dominican Republic', 'Q786'),
    'egypt': ('Egypt', 'Q79'), 'estonia': ('Estonia', 'Q191'), 'finland': ('Finland', 'Q33'), 'france': ('France', 'Q142'), 'georgia': ('Georgia', 'Q230'),
    'germany': ('Germany', 'Q183', 'Q713750', 'Q16957'), 'greece': ('Greece', 'Q41'), 'hong-kong': ('Hong Kong', 'Q8646', 'Q1054923'),
    'hungary': ('Hungary', 'Q28'), 'iceland': ('Iceland', 'Q189'), 'india': ('India', 'Q668'), 'indonesia': ('Indonesia', 'Q252'), 'iran': ('Iran', 'Q794'),
    'ireland': ('Ireland', 'Q27'), 'israel': ('Israel', 'Q801'), 'italy': ('Italy', 'Q38', 'Q172579'), 'jamaica': ('Jamaica', 'Q766'), 'japan': ('Japan', 'Q17'),
    'latvia': ('Latvia', 'Q211'), 'lebanon': ('Lebanon', 'Q822'), 'lithuania': ('Lithuania', 'Q37'), 'malaysia': ('Malaysia', 'Q833'), 'malta': ('Malta', 'Q233'),
    'mexico': ('Mexico', 'Q96'), 'netherlands': ('the Netherlands', 'Q55', 'Q29999'), 'new-zealand': ('New Zealand', 'Q664'), 'nigeria': ('Nigeria', 'Q1033'),
    'norway': ('Norway', 'Q20'), 'philippines': ('the Philippines', 'Q928'), 'poland': ('Poland', 'Q36'),
    'portugal': ('Portugal', 'Q45'), 'romania': ('Romania', 'Q218'), 'russia': ('Russia', 'Q159'),
    'serbia': ('Serbia', 'Q403'), 'slovenia': ('Slovenia', 'Q215'), 'south-africa': ('South Africa', 'Q258'),
    'south-korea': ('South Korea', 'Q884'), 'spain': ('Spain', 'Q29'), 'sweden': ('Sweden', 'Q34'), 'switzerland': ('Switzerland', 'Q39'),
    'taiwan': ('Taiwan', 'Q865'), 'turkey': ('Turkey', 'Q43'), 'ukraine': ('Ukraine', 'Q212'),
    'united-kingdom': ('the United Kingdom', 'Q145', 'Q21', 'Q22', 'Q25', 'Q26'), 'united-states': ('the United States', 'Q30'),
}
CHRISTMAS = ('Q1443316', 'Q503354', 'Q21848887', 'Q56572789')  # Christmas music, carol, hymn, Christmas-themed song


class Wikidata:
    """What is asked once in a run is not asked again: the plugins share their tables and their songs."""

    def __init__(self, source=None):
        self.source = source or Source()
        self.tables, self.known, self.sure = {}, {}, set()

    def rows(self, query):
        """The answer's rows as plain dicts. SourceError when the answer is cut or not one."""
        body = urllib.parse.urlencode({'query': query}).encode('ascii')
        answer = self.source.json(SPARQL, body, {'Accept': 'application/sparql-results+json', 'Content-Type': 'application/x-www-form-urlencoded'})
        try:
            return [{k: str(v['value']) for k, v in row.items()} for row in answer['results']['bindings']]
        except (KeyError, TypeError, AttributeError) as e:
            raise SourceError('an answer that is not a table (%s)' % e) from None

    def table(self, prop, least, only=()):
        """
        {song id: (Wikipedia pages, {values of [prop]})} of every song with a performer and [least] pages or more. The dates of
        P577 to the day alone: "P577 day". With [only], the songs with one of these values.
        """
        if (prop, least, only) in self.tables:
            return self.tables[prop, least, only]
        value = '?v' if not only else '?v . VALUES ?v { %s }' % ' '.join('wd:' + v for v in only)
        what = DAY if prop == 'P577 day' else 'wdt:%s %s' % (prop, value)
        out = {}
        for kind in KINDS:
            rows = self.rows('SELECT DISTINCT ?s ?links ?v WHERE { ?s wdt:P31 wd:%s ; wikibase:sitelinks ?links . FILTER(?links >= %d) ?s wdt:P175 [] ; %s }'
                             % (kind, least, what))
            if not rows and kind in KINDS[:3] and not only:
                raise SourceError('no song at all of kind %s' % kind)
            for r in rows:
                if not r.get('links', '').isdigit() or 'v' not in r:
                    raise SourceError('a row that is not a song: %s' % str(r)[:80])
                out.setdefault(item(r['s']), (int(r['links']), set()))[1].add(r['v'].replace(ENTITY, ''))
        self.tables[prop, least, only] = out
        return out

    def details(self, songs):
        """{song id: track} of the ones that have a name and a performer."""
        new = [s for s in songs if s not in self.known]
        for i in range(0, len(new), 150):
            facts = {}
            for r in self.rows(DETAILS % (' '.join('wd:' + s for s in new[i:i + 150]), ', '.join('"%s"' % x for x in LABELS))):
                facts.setdefault(item(r['s']), []).append((r['k'], r.get('p', ''), r.get('n', '0'), r['v']))
            for s in new[i:i + 150]:
                self.known[s] = track(s, facts.get(s, []))
                if len({p for k, p, *_ in facts.get(s, []) if k.startswith('artist:')}) == 1 or self.known[s] and named(self.known[s]['artists'], facts[s]):
                    self.sure.add(s)
        return {s: self.known[s] for s in songs if self.known[s]}

    def values(self, prop, songs):
        """{song id: {values of [prop]}} of these songs."""
        out = {}
        for i in range(0, len(songs), 400):
            for r in self.rows('SELECT DISTINCT ?s ?v WHERE { VALUES ?s { %s } ?s wdt:%s ?v }' % (' '.join('wd:' + s for s in songs[i:i + 400]), prop)):
                out.setdefault(item(r['s']), set()).add(r['v'].replace(ENTITY, ''))
        return out

    def homes(self, least):
        """
        {performer id: {ids of the countries}} of who made the songs with [least] pages or more: a person's citizenship, where a
        group is from. For somebody with more than one, the country of birth when it is among them.
        """
        out, born = {}, {}
        for kind in KINDS:
            rows = self.rows('SELECT DISTINCT ?p ?c WHERE { ?s wdt:P31 wd:%s ; wikibase:sitelinks ?links . FILTER(?links >= %d) ?s wdt:P175 ?p . ?p wdt:P27|wdt:P495 ?c }'
                             % (kind, least))
            if not rows and kind in KINDS[:3]:
                raise SourceError('nobody at all of kind %s' % kind)
            for r in rows:
                if r['c'].startswith(ENTITY):  # else "unknown"
                    out.setdefault(item(r['p']), set()).add(item(r['c']))
        more = sorted(p for p, cs in out.items() if len(cs) > 1)
        for i in range(0, len(more), 400):
            for r in self.rows('SELECT DISTINCT ?p ?c WHERE { VALUES ?p { %s } ?p wdt:P19/wdt:P17 ?c }' % ' '.join('wd:' + p for p in more[i:i + 400])):
                born.setdefault(item(r['p']), set()).add(item(r['c']))
        return {p: cs & born.get(p, set()) or cs for p, cs in out.items()}


DAY = 'p:P577/psv:P577 ?d . ?d wikibase:timePrecision 11 ; wikibase:timeValue ?v'


DETAILS = '''SELECT DISTINCT ?s ?k ?p ?n ?v WHERE { VALUES ?s { %s }
 { ?s rdfs:label ?v . BIND(LANG(?v) AS ?l) FILTER(?l IN (%s)) BIND(CONCAT("label:", ?l) AS ?k) }
 UNION { ?s wdt:P1476 ?v . BIND("title" AS ?k) }
 UNION { ?page schema:about ?s ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?v . BIND("page" AS ?k) }
 UNION { ?s schema:description ?v . FILTER(LANG(?v) = "en") BIND("about" AS ?k) }
 UNION { ?s wdt:P175 ?p . ?p wikibase:sitelinks ?n ; rdfs:label ?v . FILTER(LANG(?v) IN ("en", "mul")) BIND(CONCAT("artist:", LANG(?v)) AS ?k) }
 UNION { ?s wdt:P175 ?p . ?p wikibase:sitelinks ?n . ?page schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?v . BIND("artist:page" AS ?k) }
 UNION { ?s wdt:P1243 ?v . BIND("isrc" AS ?k) }
 UNION { ?s p:P2047/psn:P2047/wikibase:quantityAmount ?v . BIND("seconds" AS ?k) }
}'''


def item(uri):
    q = uri[len(ENTITY):] if uri.startswith(ENTITY) else ''
    if not re.match(r'^Q[1-9][0-9]*$', q):
        raise SourceError('not an item: %s' % uri[:80])
    return q


def plain(s):
    s = unicodedata.normalize('NFKD', s).casefold()
    return ''.join(c for c in s if c.isalnum())


def bare(s):
    """A page's or a label's name without what Wikipedia adds to tell it apart, and without a single's other side."""
    s = re.sub(r' \((?:[^()]* )?(?:song|single|composition|instrumental|track)\)$', '', s)
    return s.split(' / ')[0].strip()


def name_of(rows):
    """
    The song's name: its English label when another source in the item agrees (the English page, the title, another
    language's label), else what those agree on. One label is one edit away from a joke.
    """
    labels = {k[6:]: bare(v) for k, _, _, v in rows if k.startswith('label:')}
    others = [bare(v) for k, _, _, v in rows if k in ('page', 'title')] + [v for lang, v in sorted(labels.items()) if lang not in ('en', 'mul')]
    label = labels.get('en') or labels.get('mul')
    if label and (not others or plain(label) in {plain(o) for o in others}):
        return label
    counts = {}
    for o in others:
        counts.setdefault(plain(o), []).append(o)
    best = max(counts.values(), key=len, default=None)
    return best[0] if best and len(best) > 1 else next((bare(v) for k, _, _, v in rows if k == 'page'), None) or label


def performers(rows):
    """
    Who made it, the main one first. Wikidata names everybody who ever sang it, without saying who was first; the
    song's short description does ("1986 single by Europe"). When it names nobody, all of them, the best known first.
    """
    found = {}
    for k, p, n, v in rows:
        if k.startswith('artist:'):
            found.setdefault(p, [int(n), {}])[1][k[7:]] = v
    names = []
    for _, (_, by) in sorted(found.items(), key=lambda e: (-e[1][0], e[0])):
        # The page's title before the label: it is harder to change for fun.
        n = text(re.sub(r' \([^()]*\)$', '', by.get('page') or by.get('en') or by.get('mul') or ''), 200)
        if not n:
            return []
        names.append(n)
    names = named(names, rows) or names
    return names if len(names) <= MAX_ARTISTS else []


def named(names, rows):
    """The ones of [names] the song's description names, in its order."""
    about = ' '.join(v for k, _, _, v in rows if k == 'about')
    at = {n: re.search(r'(?<!\w)%s(?!\w)' % re.escape(n), about, re.I) for n in names}
    return sorted((n for n in names if at[n]), key=lambda n: at[n].start())


def track(song, rows):
    title, names = text(name_of(rows), 300), performers(rows)
    if not title or not names:
        return None
    t = {'id': song, 'title': title, 'artists': names, 'url': 'https://www.wikidata.org/wiki/' + song}
    # Only what is not in doubt: two lengths or two codes are two recordings.
    seconds = {float(v) for k, _, _, v in rows if k == 'seconds'}
    if len(seconds) == 1 and 60 <= min(seconds) <= 1800:
        t['durationMs'] = int(min(seconds) * 1000)
    codes = {v.replace('-', '').upper() for k, _, _, v in rows if k == 'isrc'}
    if len(codes) == 1 and ISRC.match(min(codes)):
        t['isrc'] = min(codes)
    return t


def chosen(ranked, tracks, before, size=SIZE):
    """
    [size] songs, the best known first, a few of each artist. A song that was in the list stays while it is near
    enough: at the edge many have the same number of pages, and a sync should not add and remove them every week.
    """
    good, seen, of = [], set(), {}
    for t in filter(None, (tracks.get(s) for s in ranked)):
        artist = plain(t['artists'][0]) or t['artists'][0]
        same = (plain(t['title']) or t['title'], artist)
        if same not in seen and of.get(artist, 0) < PER_ARTIST:
            seen.add(same)
            of[artist] = of.get(artist, 0) + 1
            good.append(t)
    kept = {t['id'] for t in good[:int(size * 1.2)] if t['id'] in before}
    for t in good:
        if len(kept) >= size:
            break
        kept.add(t['id'])
    return [t for t in good if t['id'] in kept]


def first_year(days):
    """The year of the earliest date; None when none is one."""
    years = [int(d[:4]) for d in days if re.match(r'^\d{4}-', d)]
    return min(years) if years else None


def best(table, wanted, least, limit):
    """[song id] of the ones [wanted] says yes to, the best known first; the older item first among equals."""
    ids = [s for s, (links, values) in table.items() if links >= least and wanted(s, values)]
    return sorted(ids, key=lambda s: (-table[s][0], int(s[1:])))[:limit]


KNOWN = 'the best known first: the ones with a Wikipedia page in the most languages. At most %d of each artist. From Wikidata (public domain).' % PER_ARTIST


def by_year(wikidata, today):
    """[(playlist id, name, description, [song id])]: the newest year first, then the decades."""
    songs = wikidata.table('P577', 3)
    year = {s: first_year(days) for s, (_, days) in songs.items()}
    lists = []
    for y in range(today.year, FIRST_YEAR - 1, -1):
        lists.append(('year-%d' % y, 'Songs of %d' % y, 'Songs first published in %d, %s' % (y, KNOWN),
                      best(songs, lambda s, _: year[s] == y, 3, 250)))
    for d in range(today.year // 10 * 10, FIRST_YEAR // 10 * 10 - 1, -10):
        lists.append(('decade-%ds' % d, 'Songs of the %ds' % d, 'Songs first published from %d to %d, %s' % (d, d + 9, KNOWN),
                      best(songs, lambda s, _: year[s] and d <= year[s] <= d + 9, 8, 500)))
    return lists


def by_genre(wikidata, today):
    """The same for genres, Christmas, then languages. A song in two languages is in neither list."""
    genres, tongues, days = wikidata.table('P136', 3), wikidata.table('P407', 2), wikidata.table('P577', 2)
    lists = []
    for k, (name, q) in sorted(GENRES.items(), key=lambda e: e[1][0].casefold()):
        lists.append(('genre-' + k, name, '%s songs, %s' % (name, KNOWN), best(genres, lambda _, of: q in of, 3, 500)))
    lists += for_christmas(wikidata)
    for k, (name, *qs) in LANGUAGES.items():
        lists.append(('language-' + k, 'Songs in ' + name, 'Songs in %s, %s' % (name, KNOWN), best(
            tongues, lambda s, of: of <= set(qs) and (first_year(days.get(s, (0, ()))[1]) or 0) >= NEW_ENOUGH, 2, 300)))
    return lists


def by_country(wikidata, today):
    """The same for countries: the songs whose performers are all from there."""
    songs, homes = wikidata.table('P175', 2), wikidata.homes(2)
    of = {q: k for k, (_, *qs) in COUNTRIES.items() for q in qs}
    home = {p: {of[c] for c in cs if c in of} for p, cs in homes.items()}
    lists = []
    for k, (name, *_) in sorted(COUNTRIES.items(), key=lambda e: e[1][0].removeprefix('the ').casefold()):
        lists.append(('country-' + k, 'Songs from %s' % name, 'Songs by performers from %s, %s' % (name, KNOWN), best(
            songs, lambda s, who: len(who) <= MAX_ARTISTS and all(k in home.get(p, ()) for p in who), 2, 300), {'at_least': 20}))
    return lists


def by_day(wikidata, today):
    """This week, then a list for each day of the year, from today on. A song's day is the one it was first published on."""
    days, all_days = wikidata.table('P577 day', 3), wikidata.table('P577', 3)
    first = {s: min(when) for s, (_, when) in days.items() if first_year(when) and first_year(when) == first_year(all_days.get(s, (0, when))[1])}
    of = {}
    for s in best(days, lambda s, _: s in first, 3, len(days)):
        of.setdefault(first[s][5:10], []).append(s)
    dates = [datetime.date(2024, 1, 1) + datetime.timedelta(days=i) for i in range(366)]  # a year with a 29 February
    now = dates.index(datetime.date(2024, today.month, today.day))
    dates = dates[now:] + dates[:now]
    week = {s for d in dates[:7] for s in of.get(d.strftime('%m-%d'), ())}
    lists = [('this-week', 'This week in music', 'Songs first published on these seven days of the year, from %s to %s, %s New songs every week.'
              % (day_name(dates[0]), day_name(dates[6]), KNOWN), best(days, lambda s, _: s in week, 3, 120), {'size': 50, 'at_least': 10, 'may_lose': 1})]
    for d in dates:
        lists.append(('day-' + d.strftime('%m-%d'), day_name(d), 'Songs first published on %s, in any year, %s' % (day_name(d), KNOWN),
                      of.get(d.strftime('%m-%d'), [])[:45], {'size': 30, 'at_least': 10}))
    return lists


def day_name(d):
    return '%d %s' % (d.day, d.strftime('%B'))


def for_christmas(wikidata):
    """Christmas songs, of all times, until 1969 and from 2000 on. Only where it is clear whose recording is meant: a carol was sung by everybody."""
    kinds = wikidata.table('P136', 1, CHRISTMAS)
    songs = sorted(kinds, key=lambda s: int(s[1:]))
    days = wikidata.values('P577', songs)
    wikidata.details(songs)
    year = {s: first_year(days.get(s, ())) or 0 for s in songs}
    return [(pid, name, name + about + ', ' + KNOWN, best(kinds, lambda s, _: s in wikidata.sure and start <= year[s] <= end, 1, 300)) for pid, name, about, start, end in (
        ('christmas', 'Christmas songs', '', 0, 9999), ('christmas-classics', 'Christmas classics', ' first published until 1969', 1, 1969),
        ('christmas-new', 'New Christmas songs', ' first published from 2000 on', 2000, 9999))]


def make(folder, wikidata, lists, accept_losses):
    """Fills [folder], keeping the order of [lists]. Nothing is written before Wikidata has answered everything."""
    known = wikidata.details(sorted({s for _, _, _, ids, *_ in lists for s in ids}, key=lambda s: int(s[1:])))
    for pid, name, about, ids, *rules in lists:
        rules = dict({'size': SIZE, 'at_least': 25, 'may_lose': 0.25}, **(rules[0] if rules else {}))
        folder.put(pid, name, about, chosen(ids, known, {t['id'] for t in folder.tracks(pid)}, rules['size']), at_least=rules['at_least'],
                   may_lose=1 if accept_losses else rules['may_lose'])


PLUGINS = {'songs-by-year': by_year, 'songs-by-genre': by_genre, 'songs-by-country': by_country, 'on-this-day': by_day}


def last_made(folder):
    """When a plugin last got new playlists, '' for never. The folder is not trusted: only a text is a time."""
    updated = Folder(folder).updated
    return updated if isinstance(updated, str) else ''


def main(argv, wikidata=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', required=True, help='folder with a folder per plugin; the last good files are read from it')
    ap.add_argument('--only', choices=sorted(PLUGINS))
    ap.add_argument('--accept-losses', action='store_true', help='take playlists that lost many songs too: after a change of the rules here, for example')
    ap.add_argument('--minutes', type=float, default=600, help='for all of them')
    args = ap.parse_args(argv[1:])
    now = now or datetime.datetime.now(datetime.timezone.utc)
    wikidata = wikidata or Wikidata()
    wikidata.source.give(args.minutes)
    bad = 0
    # The one that has been waiting for longest first: when the time is not enough for all, it is not always the same that go without.
    for plugin, lists_of in sorted(PLUGINS.items(), key=lambda p: last_made(os.path.join(args.out, p[0]))):
        if args.only not in (None, plugin):
            continue
        folder = Folder(os.path.join(args.out, plugin))
        order = {}
        try:
            lists = lists_of(wikidata, now)
            order = {pid: i for i, (pid, *_) in enumerate(lists)}
            make(folder, wikidata, lists, args.accept_losses)
            folder.finish(lambda p: order.get(p['id'], len(order)), now)
        except TimeUp as e:
            print('::warning::%s: %s, the rest at the next run.' % (plugin, e))
        except SourceError as e:
            print('%s: %s. What was there stays.' % (plugin, e))
        print('%s: %d playlists made, %d offered' % (plugin, folder.written, len(folder.playlists)))
        bad += not folder.written
    # Red when a plugin got nothing new, so that somebody looks: what was there is still there.
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
