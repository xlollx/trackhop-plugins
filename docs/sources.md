# Sources

Where the plugins hosted here take their data, and what allows it. Checked on 24 December 2026; checked again before
a generator uses anything new from a source.

## Used

**[Wikidata](https://www.wikidata.org/)**, by its [query service](https://query.wikidata.org/).

- License: the data is public domain, [CC0](https://www.wikidata.org/wiki/Wikidata:Licensing). No attribution is
  asked; the playlists name it all the same.
- Limits: requests one after the other, with a user agent that says who asks
  ([etiquette](https://www.mediawiki.org/wiki/API:Etiquette),
  [user agent](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)). The generators ask about
  350 questions, once a week, a second apart at least, and wait as long as an answer says.
- Used: songs with their names, performers, first dates, genres, languages, lengths, ISRC, and the number of Wikipedia
  pages; where performers are from; which films, series and games have a soundtrack album, and which songs a MusicBrainz work.
  Titles of English Wikipedia pages, as names only; no text of Wikipedia (which has another license).

**[MusicBrainz](https://musicbrainz.org/)**, by its [web service](https://musicbrainz.org/doc/MusicBrainz_API).

- License: its [core data](https://musicbrainz.org/doc/About/Data_License) is public domain, CC0: artists, recordings, releases,
  works, series, the relations between them, lengths and ISRC. Genres, tags, ratings and annotations are CC BY-NC-SA: the
  generator never asks for them (no `genres`, `tags`, `ratings` or `annotation` in a request).
- Limits: [one request a second](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) on average, with a user agent that says who
  asks. One after the other, 1.1 seconds apart at least, and again when it answers "busy". The first run asks about 1100 times; then
  an album or a song that has its playlist is asked for again every four weeks: about 400 a week.
- Used: series (the entries and the winners of song contests, their yearly albums), the first official edition of soundtrack albums, the
  recordings of a work.

## Looked at and not used

| Source | Why not |
|---|---|
| [KEXP](https://www.kexp.org/terms-and-conditions/) | Its terms allow personal, noncommercial use and no copies |
| [Radio France Open API](https://developers.radiofrance.fr/) | A key on request, for trying it out; no license for the data |
| [Sveriges Radio](https://sverigesradio.se/artikel/api-villkor) | Material only by link or stream; the interface is not maintained any more |
| [SomaFM](https://somafm.com/linktous/api.html) | "SomaFM API is no longer available to third parties" |
| NTS | No documented public interface |
| [MusicBrainz](https://musicbrainz.org/doc/About/Data_License) genres and tags | Noncommercial license (CC BY-NC-SA); its core data is CC0 |
| Series of MusicBrainz that copy a magazine's or a station's list ("The 500 greatest…") | The choice is the magazine's work, whatever the license of the data around it |
| Awards in Wikidata | Few songs have theirs: 13 for the Grammy Song of the Year, 22 for the Oscar |
| [ListenBrainz](https://listenbrainz.org/) statistics of everybody | Allowed, but not a picture of what people hear: in November 2026 one group and its members had the first 32 places |
