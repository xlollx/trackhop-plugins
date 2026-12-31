# The plugins hosted here

They are folders of JSON files on this repository's site. There is no server: nobody can see who reads which playlist, except
GitHub, which serves the files.

| Plugin | Playlists | From |
|---|---|---|
| **Songs by year** | 71 years and 8 decades | Wikidata |
| **Songs by genre and language** | 38 genres, Christmas, 14 languages | Wikidata |
| **Songs by country and region** | about 65 places | Wikidata |
| **On this day in music** | 366 days, and this week | Wikidata |
| **Song contests** | Eurovision by year and by country, Sanremo, Melodifestivalen, the winners | MusicBrainz |
| **Soundtracks** | up to 300 films, 100 TV series, 100 games | MusicBrainz, chosen with Wikidata |
| **Songs and their covers** | about 180 songs | MusicBrainz, chosen with Wikidata |

## What is in the lists

**Those from Wikidata** hold up to 100 songs each (a day 30, this week 50), at most five of the same artist. The first is the song with a Wikipedia page in the most languages. It is a
measure of how known a song is around the world, not of how good it is or how often it is played, and it has the
habits of Wikipedia: songs of the Eurovision Song Contest, for one, have pages in many languages.

- **Years and decades** go by the first publication Wikidata knows. A year needs 25 songs to have a list.
- **Genres** are the ones Wikidata names, which are not always the ones you would.
- **Languages** hold songs in that language only, from 1950 on. Songs with a political meaning are among them when they are
  well known: nobody picks or judges the songs.

- **Countries** go by the performers: a person's citizenship, where a group is from. With more than one citizenship, the country of
  birth when it is among them. A song is in a list when all its performers are.
- **Days** go by the first publication, when Wikidata knows the day. *This week in music* has the songs of the seven days from the
  run on: a sync with it brings new songs every week.
- **Christmas songs** are only those where it is clear who made them: a carol was sung by everybody.

**Those from MusicBrainz** hold the songs of what they are about, in its order:

- **Eurovision** has every entry, one recording each: a year begins with its winner, then goes by country. **Sanremo** (from 2011 on) and
  **Melodifestivalen** (from 2001 on) are the songs of the contest's own yearly albums; Sanremo's older ones have other songs among them.
- **Soundtracks** are one album each, the one with the most Wikipedia pages, in its first official edition. Not every song heard in a
  film is on its album.
- **Covers** begin with who made the song; then come the others who recorded it in a studio, the best known performer first (by the number of
  Wikipedia pages about them), 40 at most.

A wrong year or a missing performer is best corrected at the source: [Wikidata](https://www.wikidata.org/) or
[MusicBrainz](https://musicbrainz.org/). Each song's address is in the files, and the lists follow within a week, the soundtracks and the covers
within four.

## How they are made

1. Every Tuesday the [Data](../.github/workflows/data.yml) workflow runs the [generators](../generators), each of which asks its
   [source](sources.md) and writes a folder per plugin. It goes [part by part](../.github/workflows/data-part.yml): the four plugins from
   Wikidata, then each of those from MusicBrainz, 40 minutes each at most. A part that needs more goes on where it stopped at the next run.
2. A playlist that came out empty, or without more than a quarter of the songs it had, is not taken: **the last good one stays**
   (`Folder.put` in [static_plugin.py](../generators/static_plugin.py)). The same when the source does not answer; the
   run is then red. When the change is wanted, *Run workflow* has a box to take it.
3. Each part's files go to the branch `data` as soon as they are made, as one commit that replaces the one before: the repository does not
   grow. `kept.json` is the generators' own note of what they asked: it is in the branch and never on the site.
4. [Publish](../.github/workflows/publish.yml) checks every file with [hosted.py](../tools/hosted.py) and puts them on the site,
   beside the list. One missing or broken playlist stops it: the site stays as it was.

Publish stops, and says so, until every plugin has its files: after adding one, start Data by hand (*Actions → Data → Run workflow*). When a
source is busy Data keeps what the others gave: run it again for the rest.

## By hand

```sh
python3 generators/wikidata_songs.py --out data      # about twenty minutes
python3 generators/musicbrainz_lists.py --out data   # over an hour the first time, then half an hour
python3 tools/hosted.py --data data --out site
python3 -m http.server -d site                       # http://localhost:8000/data/songs-by-year/playlists.json
```

## A new one

A generator uses Python's standard library, `static_plugin.py`, and a source with a line in [sources.md](sources.md) that says what
allows it. It needs a test on recorded answers, one of them with the source down, a part in `data.yml`, and a manifest in `plugins/` with
the address `https://xlollx.github.io/trackhop-plugins/data/<name>`. Only the maintainer's plugins are hosted here; for
yours, start from the [template](write-a-plugin.md).
