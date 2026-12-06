# MatrixV3 - شكل البرنامج / How the addon is built

## بالعربي

الإضافة اتكتبت من الصفر بشكل بسيط: كل ملف ليه شغلانة واحدة واضحة.

```
default.py        نقطة الدخول: بيقرأ العنوان وينادى الـ router. مفيش منطق هنا.
resources/lib/
  kodi.py         كل كلامنا مع Kodi في الملف ده بس (إشعارات، إعدادات، قوائم).
  params.py       معالج العناوين الجديد: build_url يبني، Params يقرأ.
  router.py       الخريطة: (site, action) -> دالة. أي خطأ يتحول لإشعار، مش كراش.
  http.py         معالج الطلبات الجديد: fetch() واحدة لكل المواقع + كاش.
  items.py        Item صف واحد، directory() ترسم القايمة. باقي الكود ما يلمسش xbmcgui.
  resolve.py      ترتيب الحل: حزمة V3 أولاً، ResolveURL احتياطي.
  resolvers.py    حزمة المحللات: govid, uppom, stardima, vidtube.
  playback.py     action=play: يحل اللينك ويشغّله.
  update.py       تحديث من GitHub، مقفول افتراضيًا من الإعدادات.
  sites/arabseed.py  كل موقع ملف واحد: menu / list / search / seasons / episodes / hosts.
```

خط سير أي ضغطة:
`Kodi -> default.py -> router -> دالة الموقع -> http.fetch -> items.directory`

خط سير التشغيل:
`hosts -> action=play -> resolve.py (حزمة V3 أولاً) -> ResolveURL -> setResolvedUrl`

## English

One file, one job:

- **default.py** — entry point only. Parses the plugin URL, calls the router.
- **lib/kodi.py** — the only file that imports xbmc*. Everything else calls
  these small functions, which is why the whole addon is testable offline.
- **lib/params.py** — the new parameter handler. `build_url()` writes,
  `Params` reads. Values are URL-encoded safely, Arabic included.
- **lib/router.py** — (site, action) -> function. Errors become notifications.
- **lib/http.py** — the new request handler: one `fetch()` for every site,
  urllib only, disk cache, clear FetchError.
- **lib/items.py** — one `Item` type + `directory()` to draw a list.
- **lib/resolve.py / resolvers.py** — V3 pack first, ResolveURL fallback.
- **lib/update.py** — GitHub auto-update, disabled by default.
- **lib/sites/<name>.py** — one file per site, same six functions each.

Click flow: `Kodi -> default.py -> router -> site function -> http.fetch -> items.directory`
Play flow: `hosts -> play -> resolve.py (pack first) -> ResolveURL -> setResolvedUrl`

## Step 1o additions
- CimaNow is parked: `sites/cimanow.py` is kept but not imported or in menus/settings.
- `playback.py`: setting `playback.mode` = list (server directory) / dialog (select dialog) / auto (first working server, falls back on failure, max 8 tries). Sites register stream kinds in `playback.STREAMERS`.
- `upnext.py`: sends the Up Next data signal after playback starts. Needs the `service.upnext` add-on installed (optional import). Episode order comes from a small cache written when the episode list is shown.

## Step 1q: TMDb Helper player
- `resources/players/matrixv3.json` is a TMDb Helper player file. `tmdbhelper.py` copies it to `userdata/addon_data/plugin.video.themoviedb.helper/players/` (settings button "Install TMDb Helper player").
- It calls `site=arabseed&action=tmdbplay` with tmdb_id, season, episode. The route gets the show's names from TMDb, finds it on the site by normalized title, finds the episode, then runs `pick` (auto mode if the setting is "list").

## Step 1r: Up Next
- Last episode of a season: `upnext.NEXT_SEASON[site]` (arabseed registers `_next_season_first`) returns the first episode of the next season that has episodes, from the site. The show page URL is cached by `remember_show`.
- `signal(p, stream)` waits until the new stream is the playing file (the old episode can still be playing during an Up Next hand-over), and logs every skip with its reason ("upnext:" lines).

## Device-verified (user log, Nov 27, 2026, builds 1t/1s on his Kodi)
- Install button writes the TMDb Helper player file and sets MatrixV3 as the default player.
- Up Next chain on "عنبر الموت" S1: E1 popup -> Next plays through MatrixV3 (tmdbplay) -> E2 popup -> E3; E3 correctly gets no next (last of 3).
- Select dialog mode (pick(dialog)) and tmdbplay work.
Not verified yet: auto mode on device, next-season hand-over on the live site, Up Next signal modes (delay/off, 1u), the earlier missing-popup case (Alls Fair S2, double signal within 20 ms).

## resume.py (Step 1w) - كمّل مشاهدة
- Local only, no account. `resume.json` in the profile folder: one entry per movie/episode (page link, position, total, watched).
- `playback.start` -> `resume.start_offset` (sets Kodi `StartOffset`) and `resume.begin` (a thread that saves the position every ~10 s and when the video stops or another file starts).
- >= 90% = watched (position cleared); < 60 s is not saved. Setting: `resume.enabled`.
- Main menu row "كمّل مشاهدة" (`action=continue`, handled in default.py): newest unfinished item per show.
- Episode lists mark watched episodes (playcount). Trakt is NOT here yet.

## Auto quality (Step 1x)
- Setting `playback.quality` (site order / 1080 / 720 / 480 / 360). Only affects `auto` mode (and the TMDb Helper / Up Next auto path).
- `playback.order_by_quality`: preferred first, then lower qualities nearest first, then higher, unknown last; stable inside the same quality. Quality is read from the end of the server label ("voe.sx - 480").

## Continue watching list (Step 1z)
- `resume.show(p)`: if both movies and series are in progress, two sections (`type=movie` / `type=episode`); otherwise the list directly. Content type `movies` or `episodes`, rows typed (mediatype, tvshowtitle, season/episode), TMDb art/plot via `meta.add_tmdb` / `meta.safe_decorate`, resume point on each row (Kodi progress bar), "mm:ss | %" first in the plot.

## Resume keys (Step 2a)
- Key = type | site | name (letters/digits only, casefolded) | season | episode (numbers as ints). Built from each entry's own fields, so old files and every route (site menu, TMDb Helper, Continue) match.
- Normal episodes list: watched -> playcount, in progress -> resume bar. Play logs `resume: resuming <key> at Ns` or `nothing to resume for <key>`.

## Auto link check (Step 2b)
- `http.probe(stream)`: GET with Range 0-65535 (reads the first bytes), the same Referer/User-Agent that follow the `|` in our stream URL, no cookies. Returns the HTTP code, SLOW (-1) if no data arrives within 8 s, or 0 if unknown (no network/DNS never blocks playback).
- `playback.pick_and_play` (auto only): 401/403/404/410 or SLOW -> next server; if every server is refused it plays the first anyway. Setting `playback.verify` (default on).

## FaselHD (Step 3a) - sites/faselhd.py + sites/faselhd_player.py
Same interface as arabseed.py (menu / list / search / seasons / episodes / hosts / pick), written fresh from the live site (Nov 27, 2026); the V2 file was only a reference for the idea.
- Listing: `<div class="postDiv">` cards split one by one (poster = data-src). Carousel duplicates dropped by URL. Next page = a page link whose text is one arrow.
- Series: seasons from `#seasonList` (each season is its own page), episodes from `#epAll` (stops at the first `</div>`, the rest of the page lists unrelated episodes).
- Search: POST live-search first, then `/?s=`. The log says which one answered.
- Servers: every `player_iframe.location.href = URL` tab is a player page. `faselhd_player.py` reads its hidden stream list (string-array obfuscation) by SHAPE in plain Python, no JavaScript is run: table, lookup offset, wrappers, rotation checksum, then the final document.write / videoSrc chain. Falls back to any plain m3u8/mp4 in the page. Unknown shape -> no streams + a log line.
- Streams are signed for the IP and carry the player Referer, so they are read on the device at play time (never cached) and handed to Kodi as `url|Referer=..&User-Agent=..` (kind `direct`).
- Cloudflare: not bypassed. A 403/503 or a "Just a moment" page is logged (`faselhd: Cloudflare challenge ...`) and shown as notice 30166.
- Not built yet: TMDb Helper `tmdbplay` route for FaselHD.

## Site icons rule (Step 3b)
Every site in the main menu has its own icon file `resources/media/<site>.png` (the site's own logo on the same navy tile as the others) and its own entry in `icons.BY_STRING_ID`. A test checks that each site row has a distinct, existing icon. FaselHD logo: the site's header logo (static.faselhdcdn.com/wp-content/uploads/2022/06/logo-1.png), centred on the tile.

## FaselHD request shape (Step 3c)
V2 sends every request with a modern UA, Accept, Accept-Language and gzip headers and keeps cookies on disk (LWPCookieJar); V3 3a sent only an old Firefox/66 UA with no Accept headers and kept cookies in memory. `faselhd._get` now sends ordinary browser headers (`BROWSER_HEADERS`) and `http.fetch(cookies='faselhd')` loads/saves the site's own cookies in the profile (`cookies-faselhd.txt`). A refused request logs `server=... cf-mitigated=... cf-ray=...` (headers only). V2 also falls back to the cloudscraper library when Cloudflare answers 403; V3 does not and will not (no challenge solving).

## Remove from Continue Watching (Step 4a)
Each Continue Watching row carries a context-menu entry (`Item.menu`, shown on long-press / C) that runs `action=continue_remove`. `resume.remove` deletes the unfinished entries of that title (a series: all its unfinished episodes, otherwise the previous episode would take its place; movies and series are kept apart) and refreshes the list. Watched marks are kept, so episode lists still show what was watched. Playing the title again re-adds it.

## FaselHD notes
Step 4d: `faselhd.pick` passes `site` to `playback.pick_and_play`. `meta.carry` does not carry `site`, so resume keys defaulted to `arabseed` (Continue Watching would have opened a FaselHD page through Arabseed). Only the pick route was affected; Arabseed itself relied on the default.

## Per-site settings (Step 7a)
`sitecfg.py` is the site registry: id, name string, default domain, search flag. Each site has one settings group (settings > Sites): `site.<id>.enabled` (toggle) and `plugin_<id>.domain` (editable link; `https://` and slashes are stripped). A disabled site is not in the main menu and the router refuses it with a notice. Adding a site = one row in `sitecfg.SITES`, one settings group, one module in `sites/`.

No pairing, no QR, no cookie/User-Agent paste, no test buttons (removed in 2.0.43 on the user's request). A site that answers with a Cloudflare check is logged and shown as a notice; nothing is solved or faked.

## EgyDead + MegaMax + blocklist (Step 7b)
`sites/egydead.py`, domain from settings (default `egweg1.sbs`). Cards are `li.movieItem`; the URL kind (`/season/ /serie/ /episode/ /assembly/` or movie) decides the row. Seven episode layouts are handled (serie page, all-seasons page, season page with `EpsList`, empty season, mixed cards in categories/search, tv-shows). In lists, serie/season/episode cards are grouped into ONE row per show (`_group_shows`: same name; an undated copy merges into the only dated one, two different years stay separate); the row opens `show`, which lists every season (an episode card finds its season page through the breadcrumb). Anime sections are left out. Servers: POST `View=1` to the page gives `serversList` (watch) and `ser-link` (download).
`megamax.py` (reusable for other sites): the MegaMax `/iframe/ID` page is an Inertia app; one plain GET reads the version, a second partial GET returns `props.streams.data[].mirrors`. `/download/ID` lists qualities; one form POST per quality (with the XSRF cookie) returns the download mirrors. The ad `shortlink` in that reply is ignored.
`hosters.py` is the shared blocklist: only file lockers (rapidgator, nitroflare, send.cm, vikingfile, 1fichier ...: paid account, waiting or captcha) never appear in a server list. byse and doodstream are listed (the user's call: ResolveURL may open them on his device), last in the order. TopCinema also lists its `/<page>/download/` links as `[DL] name - quality` servers (vidtube, updown, bowfile ...). Download mirrors are shown as `[DL] quality - host` only when that host + file is not already listed (a duplicate is shown once, as a watch server).
Order: hosts V3 resolves itself first (streamruby, uqload, vidmoly), then the rest (ResolveURL). Each mirror is tried plain, then once with the MegaMax page as Referer.

## TopCinema (Step 6a) and the V3 fallback resolver
`sites/topcinema.py`, same interface as the other sites, written from the live site (Nov 27, 2026). Domain: `topcinemaa.tv` (the old `topcinema.io` redirects to it; setting `plugin_topcinema.domain`). 7 sections (foreign / Asian movies, Netflix movies, foreign / Asian series, Netflix foreign / Asian series), no anime. Listing = `Small--Box` cards; next page = the `<li>` after the active one in `ul.page-numbers`. Series page = seasons list, season page = episodes in `section.allepcont`, episode URL + `watch/` = server list. Search: `/search/?query=..&type=movies` and `type=series`; the series search returns EPISODE cards, so they are grouped by show name and opened through `action=show` (reads the show link from the episode page breadcrumb). Servers are lazy: a row is `id|i|watch page`; only when played, one POST to `Ajaxat/Single/Server.php` (id, i) returns the iframe, which goes to `resolve.resolve_stream`. Cloudflare: not bypassed; TopCinema is in `pairing.SITES` (auto offer). Not built: TMDb Helper `tmdbplay` route.

`fallback.py` ("matrixv3 resolve") is the LAST step of `resolve.resolve_stream`: V3 pack, then ResolveURL, then fallback. It downloads the embed page, un-packs the classic `p,a,c,k,e,d` script (text decoding only), reads a direct m3u8/mp4 from `file:` / `sources` / `<source>`, follows one nested iframe, and returns `link|User-Agent=..&Referer=<embed origin>`. It does not run JavaScript, solve Cloudflare/captchas, or rebuild tokens made by page scripts (Streamtape, Doodstream style), and a link bound to another IP fails on the device. Those return empty and the next server is tried.

## Tuktukcinema, UHDMovies, Shahid4u (Step 8a)
- `sites/tuktukcinema.py` (default `tuktukcinemas.com`): `Block--Item` cards, `next page-numbers`; series page = `SeriesSeasons` cards + `SeriesEpisodeCard` grid; search returns episode cards (grouped by show, `show` finds the series link on the episode page). Servers: `<li data-link>` = reversed base64 (V2 `decode()`), usually a MegaMax `/iframe/ID` (`megamax.py` opens the mirrors); downloads: `go.php?u=<base64>` (MegaMax `/download/ID`). Lockers hidden, duplicates (host + file) removed.
- `sites/uhdmovies.py` + `uhdgate.py` (default `uhdmovies.ceo`): the MatrixV2 flow, the old slower way (the title's links are prepared when it opens). `uhdgate.py` only follows the site's own pages: landing form, timer form, `dur` wait + page cookie, `lp_go` link, redirect to `driveseed.org`, `/file/ID`, `/zfile/ID` (direct mkv on workers.dev) and `/wfile/ID`. Every hop is pinned to a known host, timers over 30 s stop the chain, nothing is solved or faked. The mkv link carries `User-Agent / Referer / Origin` after `|`. Slow: about 17 s of site timers per link.
- `sites/shahid4u.py` (default `shahed4u.here`, the site redirects to another domain; the page host is accepted too): `show-card` lists, `/film/` = movie, `/episode/` and `/season/` = series (one row per show), `a.epss` season/episode lists, servers = page -> `btn download` -> download page -> `/m/` links followed with the mobile UA and the download page as Referer (`http.final_url`). The `/m/` step is NOT device-verified (it only answers inside a real session).

## Cimalight, Cimawbs (Step 8b)
Both ported from MatrixV2 (same site engine). `sites/cimalight.py` and `sites/cimawbs.py`: list cards, next page, show grouping, `openCity` season tabs, episodes per tab, search (POST ajax-search.php), servers from `downloads.php` (+ `play.php` iframes on Cimawbs, + the "xtgo" page on Cimalight). Hoster lockers are hidden. No Cloudflare solving: a refused request is logged and shown as a notice. Not device-verified.

## Akwam, Shooflive (Step 9a)
`sites/akwam.py`: V2 flow on akwam.ss. Each season is its own series page, so the list shows one row per show and "seasons" finds the other seasons by searching the show name. Servers: the page's /watch/ link -> `<source src size>` (direct mp4, played with Referer + User-Agent headers).
`sites/shooflive.py`: new port. Sections without Asian/Indian/animation. Seasons are grouped from the episode titles on the series page. Servers: the page's player iframe lists `aplr-link` buttons, each an iframe with the real hoster (resolved by the V3 resolvers).
Not device-verified.

## One row per show (Step 9b)
`seasons.py` holds the shared name key (letters and digits only) and the season number from the title (digits or Arabic ordinals). Sites whose seasons are separate pages (Akwam) merge them in the list by that key and find the other seasons by searching the show name (all result pages). Sites with season tabs on one page (Cimalight, Cimawbs, Shahid4u, Tuktukcinema) already open one show with all seasons.

## Moviztime (Step 9c)
`sites/moviztime.py`: new port from live pages. Movies = plain pages with a `data-src` player (vidhls, needs the site as Referer). Series: each season is a page, merged by `seasons.py` like Akwam; a season page has server blocks with episode buttons. Asian/Indian/animation sections left out. Not device-verified.

## TaxiElCima (Step 9d)
`sites/taxielcima.py`: lists show episode cards, so rows are merged per show (`seasons.py` key). The episode page has the seasons list (`/series/` links); the season page lists its own episodes (title key + season number must match, related cards are ignored). Servers: `data-url` items on `<page>/watch/`. Asian/Indian/anime/Kuwaiti sections left out. Domain changes often (editable in settings). Not device-verified.

## Step 9f: URL encoding + Shahid4u/UHDMovies fixes
`http.safe_url()` percent-encodes (UTF-8) any Arabic letter or space in a URL and in Referer/Origin headers, keeping existing %XX; used by `fetch`, `final_url`, `fetch_binary`, `probe`. Cause of the Shahid4u "no links": urllib raised "ascii codec" / "control characters" on Arabic or spaced page URLs. Shahid4u menu = all live sections except anime/Asian. UHDMovies: sections Latest/Movies/Web Series/TV Series/TV Shows; the series check uses the title as well as the URL (V2 only looked at the URL); the next-page link is rebuilt as section/page/N/; a multi-season page whose first season has no "Season N" heading gets its first season from the page title; uhdgate logs every hop (no tokens).

## Step 9g: locker hosts and server order
`hosters.BLOCKED` now also hides usersdrive, frdl, fast-down, forafile, savefiles, gofile, multiup (checked live: XFileSharing countdown/captcha forms or Cloudflare, no direct link). `hosters.order()` puts known video players first and byse/dood last; used by Cimalight and Cimawbs.

## Step 9h: embed form
`hosters.embed_form()` turns a `/d/ID.html` download-page link into `/embed-ID.html` for uqload, vidoba and vidspeeds (live: embed page is the playable one; /d/ gives ResolveURL a 404). Cimalight and Cimawbs mirror streamers try the embed form first, then the original link.

## Step 9i: multiup + savefiles
`multiup.py`: the multiup.io file page has a mirror form (no captcha); we GET the page, POST the form and read the host links (`nameHost` + `link`). Cimalight/Cimawbs list the ones that are not lockers (mixdrop, etc.). savefiles is unhidden: his device log showed /e/ID resolves while /d/ID fails, so `hosters.EMBED_FORMS`/`embed_forms()` rewrite /d/ to the embed form before ResolveURL (also hanerix, anafast, vidoba, vidspeeds, uqload).

## Step 9j: title cleaning
`titles.clean()` strips site boilerplate; `items.Item` applies it to movie/tvshow rows only (episodes, seasons and servers untouched). Year and season text stay. If cleaning would empty a title the original is kept.

## Step 9k: UHDMovies qualities
`uhdgate.parse_zfile` used to accept only 2160p/1080p/720p in the file name, so 480p/576p/4K buttons silently gave no row; it now accepts any resolution and keeps the size. `uhdmovies._movie_labeled()` reads "resolution | size | specs" from the line above each button, and `_collect` logs one line per button (how many links it gave). Rows are only merged when the final link is identical. Season-pack (zip) buttons are not supported yet.

## Step 9l: UHDMovies series labels
Series pages have, per season, several quality blocks (heading line + one button per episode + a Zip/Pack button). `_episode_labeled()` keeps the heading of each block as the label of its episode buttons; the episode row passes `links` and `labels` (joined by `~`) to the hosts list. Zip/Pack buttons lead to archives (not playable) and are ignored.

## Step 9m: Shahid4u device reports
fastvid: /d/ is a download page, /v/ is the player (EMBED_FORMS). filemirage, clicknupload and megaup are lockers (megaup serves an HTML landing page under a .mp4 URL, and its real link sits behind a Cloudflare challenge), so they are hidden; `resolve.resolve_stream` no longer treats a blocked host's .mp4 URL as direct. Shahid4u server rows go through `hosters.order`.

## Step 9n: filemirage
`resolvers.FileMirageResolver`: the file page's Download button is a JS redirect to /file/direct/<uuid>, which answers 302 to store*.filemirage.com/f/<uuid> (video/mp4, Range supported, no captcha, no Cloudflare challenge). We follow the redirect with `http.final_url` (headers only). filemirage is unhidden; clicknupload stays hidden (captcha).

## Step 9o: dl365s.com cert + precheck log
s*.dl365s.com serves only its leaf certificate (no intermediate), so libcurl in Kodi fails with error 60 on a PC without that CA. Akwam rows for that host add `verifypeer=false` (that host only, logged). `items.precheck_log()` (setting `diag.precheck`, off by default) sends one Range request with the play headers and logs status/content-type ("html page", "http 403"). It only logs and never blocks playback.

## Step 9p: frstream
`resolvers.FrStreamResolver`: the /e/ player is an obfuscated SPA, but /d/<id> is a plain page whose JSON has a signed `downloadUrl` (mp4). We read it with plain requests. Their CDN (fs-0-3g-fr) answered 500 from the dev server, so whether it plays on the user's device is open.

## Step 9q: global search
Before: the main-menu Search row pointed at the first enabled site flagged `search: True` in sitecfg, which was only ArabSeed. `globalsearch.py` now asks for the text once, runs every enabled site's own `search` route in a daemon thread (30 s limit per run; keyboard/directory/notify are redirected per thread, so no site draws anything itself), keeps movie/tvshow rows only, groups them by site order and marks each title with the site name. Each site's own Search row stays.

## Step 9r: global search metadata
The merged list now uses content `movies` (or `tvshows` when every row is a series) instead of `videos`, and the site name is `Item.suffix` (label only), so `title`, `tvshowtitle`, `year`, `mediatype` and TMDb ids stay clean for Kodi and TMDb Helper.

## Step 9s: TMDb Helper play on every site (movies)
Before: the player file pointed only at ArabSeed (`site=arabseed&action=tmdbplay`), and only `arabseed.py` had that route. Now `tmdbplay.py` registers a `tmdbplay` route for every site and for `site=auto`.
Flow for a movie: TMDb id -> names + year (`tmdb.names`, `tmdb.year`) -> the site's own `search` route, captured by `globalsearch.search_all` -> `pick_row` (title match, ignores a trailing year, movie rows only, year within 1) -> the site's own `pick` route in auto mode.
`site=auto` searches all enabled sites in parallel, then tries matches in menu order. A site that fails is skipped without telling Kodi; only if none plays does Kodi get one failure.
Series: ArabSeed keeps its own route (`tmdbplay_own`). Other sites show "coming in a later version".
Player files: `matrixv3.json` is "MatrixV3 Auto" (movies auto, episodes ArabSeed). `tmdbhelper.install` also writes `matrixv3_<site>.json` for each enabled site and deletes files of disabled ones.

## Step 9t (2.0.69)
`tmdb.names`: movies whose original language is `ar` (or whose original title is Arabic) list the Arabic title first (original, ar-EG, settings language), then English; other titles keep English first and Arabic last. `tmdbplay.arnorm` unifies tashkeel/tatweel, alef, yaa and taa-marbuta before comparing site rows with TMDb names. Up to 6 search terms per site.
Also 9t: device log showed `playback.mode=dialog` made "MatrixV3 Auto" open a server dialog on every matched site (nothing played). `tmdbplay._how(auto=True)` forces `mode=auto` for site=auto; single-site entries keep the user's mode (list -> auto).

## Step 9u (2.0.70)
Series TMDb play on every site. `tmdbplay._run_tv`: names (same Arabic/language order as movies, no year filter) -> site `search` route captured by `globalsearch.search_all` -> best `tvshow` row (`pick_row(kind='tvshow')`) -> `episode_query` walks the site's own routes with `_capture` (rows are caught, not drawn): show row -> `seasons` -> the season row with TMDb's season number -> `episodes` -> the episode row (number compared as int, so `01` == `1`) -> the site's `pick` route with `mt=episode`, `season`, `episode`. Auto tries matched sites in menu order, each quiet (`_try_quiet`), always `mode=auto`; ArabSeed keeps its own route (`tmdbplay_own`, now honours `mode=`). Every per-site player file and the Auto file carry `play_episode`.

## Step 9v (2.0.71)
`http.fetch` wraps `_fetch`: a response with `cf-mitigated=challenge` marks the host in `profile/challenge.json` for `COOLDOWN` (600 s). While `http.fast_skip[0]` is True (set by `globalsearch.search_all`, so global search and Auto) a cooling host raises `FetchError('skipped (challenge cooldown)')` without a request; browsing one site normally still tries. Optional per-site setting `plugin_<id>.alt` (comma list, `-` = none) lists alternate domains tried with the same URL when the main host is challenged or unreachable. Nothing is solved or spoofed.

## Step 10 (2.0.72): Laroza
`sites/laroza.py`: every card is one video page, series cards are grouped into one row per show by the text before "الحلقة". Seasons and episodes come from `SeasonsBox` / `SeasonsEpisodes[data-serie=N]` on any episode page. Servers: video page -> `play.php?vid=ID` (Referer = video page) -> `data-embed-url`. `_get` follows META refresh (category slugs like `arabic-movies` redirect to the current numbered slug). Fixtures: `laroza_*.html`.

## Step 11 (2.0.73): UHDMovies speed
`uhdmovies._collect` resolves every quality button through `_resolve_all`: one thread per button (max 8), each with its own `uhdgate.Session`, so the site's timers run side by side (total = slowest button). `_resolve_one` keeps a successful result 10 minutes in `profile/cache/uhd_<sha1>.json` (atomic write); failures are never cached; one crashing button returns `[]` and does not drop the others. Timers are not shortened.

## Step 12 (2.0.74): FaselHD episode links
`faselhd.EPISODE_URL` accepts `/episodes/`, `/asian-episodes/` and `/anime-episodes/` in the #epAll block. Before, only `/episodes/` matched, so Anime and Asian series showed 0 episodes. Anime sections stay (his choice).

## Step 13 (2.0.75): TMDb Helper id kept
`tmdbplay` adds `tmdb_id` to the pick query (series and movies); `meta.KEYS` carries it to the play route; `meta.for_play` calls `tmdb.enrich_id` with it and only falls back to the title search when no id was given.

## Step 14 (2.0.76): English show name experiment
`tmdb.english_name` gives the English TMDb name; `meta.for_play` sets it as tvshowtitle/originaltitle when a tmdb_id was passed (TMDb Helper path), keeps the given id over the cached one, and logs one `meta: tmdb ok|empty ...` line. `tmdb.enrich_id` returns {} when TMDb does not answer.

## Step 15 (2.0.77): My List + diagnostics
`favorites.py`: a local list ("قائمتي"). `favorites.menu_for(item)` returns the long-press entry for any row with mediatype movie/tvshow and a plugin URL; `items._to_listitem` adds it when the row brought no menu of its own. Add stores the row's own plugin URL (plus title/thumb/year/type/folder flag) in `profile/favorites.json` under a sha1 key, so opening a favorite behaves exactly like opening the original row; remove deletes and refreshes. Main menu row 30240 with the `favorites` star icon; `default.py` routes `favorites` / `fav_add` / `fav_remove`. File reads are cached by mtime so long lists stay cheap.
Diagnostics: setting `diag.debug` (default off). `router.dispatch` on an exception still logs the traceback; with debug on it also shows the real error line on screen (otherwise the generic "an error happened"). `kodi.log_debug` logs extra lines in debug mode only. Settings button `diag.clearcache` runs `action=clear_cache`: `http.clear_cache` deletes the saved page cache and the notification says how many files went.

## Step 16 (2.0.78): subtitles on play + movie watched marks
`subtitles.py`: at play time (`playback.start`), if the TMDb meta has an IMDb id, one JSON lookup on the public OpenSubtitles v3+ endpoint (`/ar/.../subtitles/movie|series/ttID[:S:E].json`, 2-letter language code) and one download (4s/6s timeouts, day/week cache) converted from VTT to SRT in `profile/subtitles/`; `items.resolve_and_play` attaches it with `ListItem.setSubtitles`. Settings: `subs.enabled` (default on), `subs.lang` (default `ar`). Any failure is a log line only; playback is never delayed or blocked by subtitles.
Watched marks for movies: `items._mark_progress` runs in `directory()` and reads `site`/`sName` from each movie row's own plugin URL, then sets playcount=1 (watched) or a resume progress bar from the local resume store. Episodes were already marked by each site; movies were not covered before. Rows that already carry playcount/resume (Continue watching) are left alone.

## Step 17 (2.0.79): optional custom DNS + movie resume tests
`pubdns.py`: when `dns.server` is not "system" (choices: 1.1.1.1, 8.8.8.8, or a custom IPv4 from `dns.custom`), a getaddrinfo wrapper resolves http/https hostnames with a raw UDP DNS query to that server (2s timeout, 1h cache) and connects to the returned IP; TLS SNI and the Host header keep the original domain. Any error or empty answer falls back to the system resolver, so a bad DNS server can never cut the addon off. It only changes which DNS server answers the lookup - no site protection is touched. The wrapper reads the setting on every call, so toggling it takes effect immediately; log lines `pubdns: <host> -> <ip>`.
Resume-from-last-point: the resume chain (save_position -> start_offset -> StartOffset) is key-based and type-agnostic, so movies were already covered; Step 17 adds explicit movie-cycle tests to lock that in (watched marks/progress bars for movies landed in 2.0.78).

## Step 18 (2.0.80): settings.xml schema fix
Kodi's v2 settings format has no setting type "select" - the DNS server setting broke the settings screen on device. It now uses type="string" with a list control and option constraints, the same pattern as tmdb.lang. A test now validates every setting's type against Kodi's accepted set (action/addon/boolean/date/integer/label/number/path/sep/slider/string/time), requires a control and a non-empty default on each setting, and checks that option labels have strings.

## Step 19 (2.0.95): debug-logging build
`resources/lib/logsafe.py` (no Kodi imports): `redact()` hides passwords, tokens, API keys, csrf values, session ids, Cookie/Set-Cookie/Authorization headers, Kodi `|Header=` suffixes and user:pass@ in URLs. `snippet()` and `short()` make short, clean page or title text for the log. Every line that goes through `kodi.log`, `log_error` or `log_debug` is redacted first.
`kodi.trace(msg)` writes `[MatrixV3] TRACE:` lines, gated by setting `diag.trace` (default on in this build; turn it off to quiet the log). Traced steps: `router` (route and parameter names only), `http` (method, URL, status, bytes, time; form key names only, never values), `arabseed` (search terms, search URLs, card KEPT/REJECTED with reason, episode numbers and URL paths, servers per episode), `playback` (server order, each try, resolved host, probe PASS/FAIL with status), `failover` (reason, next candidates), `resolve` (host, result, time), `upnext` (wait result and the data sent to Kodi, cut to 800 characters).
Behavior is unchanged; only log lines were added. Tests: `tests/test_logsafe.py` (`python3 -m unittest discover -s tests -v` from the repo root) cover the redaction helper, the log path and the setting default.
