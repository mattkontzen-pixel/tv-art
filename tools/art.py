"""Weekly TV art: pick, review and publish 100 public-domain paintings a week.

  art.py list                    find every usable painting            -> pool.json
  art.py draft 2027-01-10        choose that week's 100 plus spares     -> review/<week>/ (sheets to look at)
  art.py approve 2027-01-10 Q1,Q2   leave those out, lock the week      -> weeks/<week>.json
  art.py publish                 this week and next week                -> site/ (art.json and pictures)

A week is named after its Sunday and starts at 00:00 that day in Chicago (Saturday midnight).
history.json: every painting ever shown or turned down; none of them is picked again.
favorites.json: ids that stay in every week, or {"id": "...", "week": "..."} to bring one back once.
"""
import datetime as dt, hashlib, http.client, io, json, os, re, shutil, sys, time
import urllib.error, urllib.parse, urllib.request
from collections import Counter
from zoneinfo import ZoneInfo

ROOT = os.environ.get("ART_ROOT", os.getcwd())
UA = {"User-Agent": "WeeklyTvArt/1.0 (personal picture frame)"}
ZONE = ZoneInfo("America/Chicago")
COUNT, SPARE, PER_ARTIST = 100, 30, 12
LO, HI, MIN_W = 1.45, 2.2, 3000
SIZES = {"4k": (3840, 2160, 3_300_000), "hd": (1920, 1080, 700_000)}
LAST_DEATH, LAST_YEAR = 1955, 1930   # clear in the US, and in most countries
CLASSES = ["Q3305213", "Q134194", "Q22669139", "Q11060274", "Q18219090", "Q15727816", "Q18761202"]
# Every week has one theme. (name, months it suits or () for any, what must match).
# The match looks at the title, what the painting shows, its genre, its movement and the artist's movement and country.
ANY = ()
THEMES = [
    ("Winter and snow", (1, 2), r"winter|snow|\bice\b|skat|frost|sled"),
    ("Christmas", (12,), r"christmas|nativity|adoration of the|magi\b|annunciation|shepherds|holy family|winter|snow"),
    ("Spring and gardens", (3, 4, 5), r"spring|garden|blossom|orchard|\bpark\b"),
    ("Flowers", (2, 4, 5, 6), r"flower|bouquet|rose\b|roses|tulip|poppy|poppies|iris|sunflower|lil(?:y|ies)"),
    ("Autumn and harvest", (9, 10, 11), r"autumn|harvest|haystack|wheat|\bfall\b|grape|vineyard"),
    ("Oceans and coasts", (6, 7, 8), r"\bsea\b|seascape|coast|beach|ocean|cliff|shore|wave|marine"),
    ("Ships and harbors", (6, 7, 8, 9), r"\bship|harbou?r|\bport\b|sail|\bboat|fleet|naval|regatta"),
    ("Mountains", ANY, r"mountain|\balp|\bpeak\b|sierra|valley|volcano|glacier"),
    ("Rivers, lakes and waterfalls", ANY, r"river|\blake\b|waterfall|\bfalls\b|stream|bridge|canal|pond"),
    ("Forests and trees", (9, 10, 11), r"forest|\bwoods?\b|\btrees?\b|oak|birch|\bpine"),
    ("Sunrise, sunset and moonlight", ANY, r"sunset|sunrise|moon|twilight|dusk|dawn|evening|night"),
    ("Storms and big skies", (3, 4, 8, 9), r"storm|cloud|rain|thunder|lightning|tempest|wind\b"),
    ("Venice and Italy", ANY, r"venice|venetian|\brome\b|roman campagna|naples|florence|tivoli|capri|grand canal"),
    ("Paris and France", (4, 7), r"\bparis\b|seine|boulevard|montmartre|normandy|argenteuil|giverny|provence"),
    ("Cities and streets", ANY, r"cityscape|\bstreet|\bsquare\b|market|city|town"),
    ("Horses", (5,), r"\bhorses?\b|equestrian|racecourse|jockey|cavalry"),
    ("Animals", ANY, r"\bdogs?\b|\bcats?\b|\blion|\bcows?\b|cattle|sheep|\bbirds?\b|\bdeer|animal"),
    ("Farms and country life", (7, 8, 9), r"farm|village|rural|peasant|cottage|\bmill\b|windmill|pasture"),
    ("Food and still life", (11,), r"still life|\bfruit|kitchen|breakfast|\bmeal\b|banquet|feast|bread"),
    ("Music and dance", ANY, r"\bmusic|\bdanc|concert|\bball\b|ballet|guitar|violin|\blute\b|piano"),
    ("The American West and wilderness", (7,), r"yosemite|yellowstone|rocky mountain|\bbison|cowboy|hudson river school|sierra nevada|grand canyon|luminism"),
    ("Impressionism", ANY, r"(?<!post-)(?<!post)impressionis"),
    ("Post-Impressionism", ANY, r"post-?impressionis|pointillis|neo-impressionis|les nabis|fauvis"),
    ("The Dutch Golden Age", ANY, r"dutch golden age|dutch republic"),
    ("Romanticism", ANY, r"romanticis"),
    ("The Renaissance", ANY, r"renaissance|mannerism"),
    ("The Baroque", ANY, r"baroque"),
    ("Realism", ANY, r"realis"),
    ("Russian masters", ANY, r"russian empire|peredvizhniki"),
    ("Scandinavian light", (1, 6), r"denmark|sweden|norway|finland|skagen"),
    ("British painters", ANY, r"united kingdom|great britain|england|pre-raphaelite"),
    ("Japan and Asia", (3, 4), r"japan|ukiyo|china|chinese|india\b|korea"),
    ("Great moments in history", (7, 11), r"history painting|battle|signing|declaration|coronation|landing of|crossing"),
    ("Myths and legends", (10,), r"mytholog|legend|ulysses|odyss|arthur|dragon|fairy|allegory"),
    ("Trains, travel and roads", ANY, r"railway|\btrain\b|station|\broad\b|carriage|stagecoach|travel"),
]
# One week a month is built around that month's US heritage month: art by people of that heritage.
# month: (name, which Sunday, what the ARTIST's background must match, hold these back from ordinary weeks)
HERITAGE = {
    2: ("Black History Month", 2, r"african.americans?|afro-|black people|black british|haitian", True),
    3: ("Women's History Month", 2, r"^female$|^woman$", False),
    4: ("Arab American Heritage Month", 2, r"\barabs?\b|lebanon|lebanese|syria|egypt|iraq|morocco|algeria|tunisia|palestin|jordan", True),
    5: ("Asian American and Pacific Islander Heritage Month", 2, r"japan|china|chinese|qing|ming dynasty|korea|joseon|india\b|british raj|philippines|filipino|vietnam|thailand|indonesia|hawai|asian american|persia|\biran", False),
    6: ("Caribbean American Heritage Month", 2, r"cuba|puerto ric|jamaica|haiti|dominican|trinidad|barbados|bahamas|martinique|guadeloupe|danish west indies|virgin islands|curaçao", True),
    7: ("French American Heritage Month", 2, r"^france$|french", False),
    9: ("Hispanic Heritage Month", 3, r"\bspain|spanish|mexic|argentin|chile|peru\b|colombia|venezuela|uruguay|ecuador|bolivia|cuba|puerto ric|guatemala", False),
    10: ("Italian American Heritage Month", 2, r"ital(?:y|ian)|venice|venetian|florence|papal states|duchy of milan|kingdom of naples|genoa|siena", False),
    11: ("Native American Heritage Month", 2, r"native american|indigenous peoples? of|\b(?:lakota|sioux|cheyenne|kiowa|arapaho|navajo|pueblo|hopi|cherokee|iroquois|seneca|tuscarora|ojibwe|chippewa|crow|ho-chunk)\b", True),
}
# Fixed yearly weeks. Each has steps: the closest matches come first, then wider ones fill the week.
SPECIAL = {
    "The Rhine and the Rhineland": [
        lambda w: re.search(r"\brhine|\brhein|rhenish|d[uü]sseldorf(?! school)|cologne|k[oö]ln\b|koblenz|coblen[tc]z|\bbonn\b|\bmainz|bacharach|lorele[iy]|drachenfels|siebengebirge|mos(?:el|elle)\b|aachen|eifel", text(w), re.I),
        lambda w: re.search(r"^(?:albert bierstadt|andreas achenbach|oswald achenbach|johann wilhelm schirmer|carl friedrich lessing)$", w["artist"], re.I),
        lambda w: re.search(r"castle|\bburg\b|cathedral", text(w), re.I) and re.search(r"german|prussia", text(w), re.I)],
    "Pilgrims, ships and early New England": [
        lambda w: re.search(r"pilgrim fathers|\bpilgrims\b|mayflower|plymouth|puritan|thanksgiving|le[iy]den\b|delfs?haven|new england|massachusetts|cape cod|cape ann|gloucester harbor|connecticut|rhode island|\bmaine\b", text(w), re.I),
        lambda w: w["year"].isdigit() and 1600 <= int(w["year"]) <= 1630 and re.search(r"netherlands|dutch", text(w), re.I),
        lambda w: re.search(r"\bships?\b|sailing|\bfleet\b", text(w), re.I)],
}
HERITAGE_MIN = 30   # a heritage week can be smaller than 100: better fewer good ones than filler
# Titles that nearly always mean nudity or gore. Everything else is still checked by eye.
AVOID = re.compile(r"\bnud|naked|bath(?!\s*(?:abbey|road))|venus|odalisque|nymph|leda|dana[eë]|susanna|bacch|"
                   r"satyr|\beve\b|adam and|rape|cupid|\bamor\b|psyche|diana and|three graces|massacre|"
                   r"martyr|behead|crucifi|flaying|autopsy|anatomy|execution|olympia", re.I)


def p(*a): return os.path.join(ROOT, *a)


def load(name, default):
    try:
        with open(p(name), encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return default


def save(name, data):
    os.makedirs(os.path.dirname(p(name)) or ".", exist_ok=True)
    with open(p(name) + ".part", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(p(name) + ".part", p(name))


def get(url, tries=7):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1: raise
            wait = e.headers.get("Retry-After", "")
            time.sleep(min(900, int(wait)) if wait.isdigit() else 15 * (i + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead):
            if i == tries - 1: raise
            time.sleep(10 * (i + 1))


def api(host, **q):
    q.update(format="json", formatversion=2, maxlag=5)
    for i in range(8):   # "busy" can come as a normal answer: never take it for missing pictures or names
        d = json.loads(get(f"https://{host}/w/api.php?" + urllib.parse.urlencode(q)))
        if "error" not in d: return d
        if d["error"].get("code") not in ("maxlag", "ratelimited", "readonly"): break
        time.sleep(15 * (i + 1))
    raise RuntimeError(f"{host}: {d['error']}")


def image_info(files):
    """Size, address and licence of up to 50 pictures, by file name."""
    try:
        d = api("commons.wikimedia.org", action="query", prop="imageinfo", iiprop="url|size|mime|extmetadata",
                iiurlwidth=3840, iiextmetadatafilter="LicenseShortName", titles="|".join("File:" + f for f in files))
    except urllib.error.HTTPError as e:
        if e.code != 414 or len(files) < 2: raise
        half = len(files) // 2   # very long names: ask for fewer at a time
        return {**image_info(files[:half]), **image_info(files[half:])}
    return {x["title"][5:]: x["imageinfo"][0] for x in d.get("query", {}).get("pages", []) if x.get("imageinfo")}


def best(e, k):
    """The value Wikidata prefers, as its query service gives: preferred rank first, never a deprecated one."""
    c = [c for c in e.get("claims", {}).get(k, []) if "datavalue" in c["mainsnak"] and c.get("rank") != "deprecated"]
    c.sort(key=lambda c: c.get("rank") != "preferred")
    return c[0]["mainsnak"]["datavalue"]["value"] if c else None


def sparql(q):
    return json.loads(get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)))["results"]["bindings"]


def week_start(week):
    """Epoch seconds of Saturday midnight going into this Sunday, Chicago time (follows daylight saving)."""
    d = dt.date.fromisoformat(week)
    if d.weekday() != 6: raise SystemExit(f"{week} is not a Sunday")
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=ZONE).timestamp())


def this_week(now=None):
    now = now or dt.datetime.now(ZONE)
    return (now.date() - dt.timedelta(days=(now.weekday() + 1) % 7)).isoformat()


def add_weeks(week, n): return (dt.date.fromisoformat(week) + dt.timedelta(weeks=n)).isoformat()


# ---------------------------------------------------------------- list
def make_list(min_fame=2):
    works = {}; old = {w["id"]: w for w in load("pool.json", [])}   # an earlier list is kept and added to

    def add(rows):
        for r in rows:
            v = {k: x["value"] for k, x in r.items()}
            q = v["i"].rsplit("/", 1)[1]
            if q in old: continue
            works.setdefault(q, dict(id=q, fame=int(v["n"]), artist_id=v.get("c", "").rsplit("/", 1)[-1],
                died=v.get("d", "")[:4], year=v.get("y", "")[:4],
                file=urllib.parse.unquote(v["img"].rsplit("/", 1)[1]).replace("_", " ")))

    bands = [">= 12", ">= 6 && ?n < 12", "= 5", "= 4", "= 3", "= 2", "= 1"]
    bands = bands[:{6: 2, 5: 3, 4: 4, 3: 5, 2: 6, 1: 6 if old else 7}[min_fame]]   # the last one is huge, and is in the earlier list
    for cls in CLASSES:
        for band in bands:
            try:
                rows = sparql(f"""SELECT ?i ?n ?img ?c ?d ?y WHERE {{ ?i wdt:P31 wd:{cls}; wikibase:sitelinks ?n;
                  wdt:P18 ?img. FILTER(?n {band}) OPTIONAL {{ ?i wdt:P170 ?c. OPTIONAL {{ ?c wdt:P570 ?d }} }}
                  OPTIONAL {{ ?i wdt:P571 ?y }} }}""")
            except Exception as e:
                print("skipped", cls, band, repr(e)); continue
            print(cls, band, len(rows), flush=True)
            add(rows)
            time.sleep(3)
    if min_fame <= 1:   # the many without a Wikipedia page: a slice at a time, and only those whose measurements are already wide
        for start in range(0, 2_000_000, 50_000):
            for split in (50_000, 10_000):   # smaller slices if the big one takes too long
                rows, found, failed = [], 0, False
                for at in range(start, start + 50_000, split):
                    try:
                        found += int(sparql(f"""SELECT (COUNT(*) AS ?n) WHERE {{ SELECT ?i WHERE {{ ?i wdt:P31 wd:Q3305213 }} LIMIT {split} OFFSET {at} }}""")[0]["n"]["value"])
                        rows += sparql(f"""SELECT ?i ?n ?img ?c ?d ?y WHERE {{
                          {{ SELECT ?i WHERE {{ ?i wdt:P31 wd:Q3305213 }} LIMIT {split} OFFSET {at} }}
                          ?i wdt:P2048 ?h; wdt:P2049 ?w; wdt:P18 ?img; wikibase:sitelinks ?n. FILTER(?w > 1.4 * ?h && ?w < 2.3 * ?h)
                          OPTIONAL {{ ?i wdt:P170 ?c. OPTIONAL {{ ?c wdt:P570 ?d }} }} OPTIONAL {{ ?i wdt:P571 ?y }} }}""")
                    except Exception as e: print("skipped slice", at, split, repr(e), flush=True); failed = True
                    time.sleep(3)
                add(rows)
                if not failed: break
            print("slice", start, found, "looked at,", len(rows), "wide,", len(works), "in all", flush=True)
            if not failed and not found: break
    allw, out, why = sorted(works.values(), key=lambda w: (-w["fame"], w["id"])), [], Counter()
    for n in range(0, len(allw), 50):
        chunk = allw[n:n + 50]
        info = image_info([w["file"] for w in chunk])
        for w in chunk:
            f = info.get(w["file"]) or info.get(w["file"][:1].upper() + w["file"][1:])
            if not f: why["no file"] += 1; continue
            lic = f.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
            w.update(w=f["width"], h=f["height"], bytes=f["size"], url=f["url"], thumb=f.get("thumburl"),
                     page=f.get("descriptionurl"), licence=lic)
            r = usable(w); why[r or "usable"] += 1
            if not r: out.append(w)
        time.sleep(.5)
        if n % 1000 == 0: print(n, "of", len(allw), dict(why), flush=True)
    for n in range(0, len(out), 50):   # names, only for the ones that can be used
        names = labels({w["id"] for w in out[n:n + 50]} | {w["artist_id"] for w in out[n:n + 50] if w["artist_id"][:1] == "Q"})
        for w in out[n:n + 50]:
            w["title"], w["artist"] = names.get(w["id"], ""), names.get(w["artist_id"], "Unknown artist")
        time.sleep(.5)
    tag(out)
    out = [w for w in out if w["title"] and not AVOID.search(w["title"])]
    out = sorted(out + list(old.values()), key=lambda w: (-w["fame"], w["id"]))
    save("pool.json", out); print(dict(why)); print(len(out), "in the pool")


def tag(works):
    """Adds what each painting shows, its genre and movement, and the artist's movement and country."""
    shows, artist = {"P180", "P136", "P135"}, {"P135", "P27"}   # an artist's own list of genres says nothing about this painting
    who = {"P172", "P27", "P21"}                                # ethnic group, country, gender
    own = {w["id"] for w in works}; ids = sorted(own | {w["artist_id"] for w in works if w["artist_id"][:1] == "Q"}); links, back = {}, {}
    for n in range(0, len(ids), 50):
        d = api("www.wikidata.org", action="wbgetentities", props="claims", ids="|".join(ids[n:n + 50]))
        for q, e in d.get("entities", {}).items():
            links[q] = {c["mainsnak"]["datavalue"]["value"]["id"] for k in (shows if q in own else artist) for c in e.get("claims", {}).get(k, [])
                        if "datavalue" in c["mainsnak"]}
            back[q] = {c["mainsnak"]["datavalue"]["value"]["id"] for k in who for c in e.get("claims", {}).get(k, [])
                       if "datavalue" in c["mainsnak"]}
        time.sleep(.5)
    names = labels(set().union(*links.values(), *back.values())) if links else {}
    for w in works:
        w["tags"] = sorted({names[t] for q in (w["id"], w["artist_id"]) for t in links.get(q, ()) if t in names})
        w["by"] = sorted({names[t] for t in back.get(w["artist_id"], ()) if t in names})


def usable(w):
    if w["died"].isdigit() and int(w["died"]) > LAST_DEATH: return "copyright"
    if not w["died"].isdigit() and not w["year"].isdigit(): return "undated"
    if w["year"].isdigit() and int(w["year"]) > LAST_YEAR: return "copyright"
    if not re.search(r"public domain|cc0|pdm|no restrictions", w["licence"], re.I): return "licence"
    if not LO <= w["w"] / w["h"] <= HI: return "shape"
    if w["w"] < MIN_W: return "too small"


def labels(ids):
    ids, out = sorted(ids), {}
    for n in range(0, len(ids), 50):
        d = api("www.wikidata.org", action="wbgetentities", props="labels", languages="en|mul|fr|de|es|it|nl", ids="|".join(ids[n:n + 50]))
        for q, e in d.get("entities", {}).items():
            l = e.get("labels", {})
            for lang in ("en", "mul", "fr", "de", "es", "it", "nl"):
                if lang in l: out[q] = l[lang]["value"]; break
    return out


# ---------------------------------------------------------------- draft / approve
def text(w): return " | ".join([w["title"], *w.get("tags", [])])


def matches(theme, w): return re.search(theme[2], text(w), re.I)


def special_for(week):
    """The second Sunday of August, and the Sunday before Thanksgiving (the fourth Thursday of November)."""
    d = dt.date.fromisoformat(week)
    if d.month == 8 and 8 <= d.day <= 14: return "The Rhine and the Rhineland"
    if d.month == 11 and 22 <= (d + dt.timedelta(days=4)).day <= 28 and d.day < 25: return "Pilgrims, ships and early New England"


def special_picks(name, pool, used, limit):
    files, per, got = set(), Counter(), []
    for step in SPECIAL[name]:
        for w in pool:
            if len(got) >= limit: return got
            if w["id"] in used or w["file"] in files or per[w["artist"]] >= PER_ARTIST * 2 or not step(w): continue
            per[w["artist"]] += w["artist"] != "Unknown artist"; files.add(w["file"]); got.append(w)
    return got


def heritage_for(week):
    d = dt.date.fromisoformat(week); h = HERITAGE.get(d.month)
    return h if h and (d.day - 1) // 7 + 1 == h[1] else None


def of_heritage(h, w): return any(re.search(h[2], b, re.I) for b in w.get("by", []))


def heritage_picks(h, pool, used, limit):
    files, got = set(), []
    for w in pool:   # no per-artist cap here: some months have few artists with free-to-use work
        if len(got) < limit and w["id"] not in used and w["file"] not in files and of_heritage(h, w):
            files.add(w["file"]); got.append(w)
    return got


def week_files(): return sorted(f for f in os.listdir(p("weeks")) if f.endswith(".json")) if os.path.isdir(p("weeks")) else []


def theme_for(week, pool, used, need):
    """A theme that suits the month, wasn't used lately, and still has enough unseen paintings."""
    month = dt.date.fromisoformat(week).month
    last = {}
    for f in week_files():
        if f[:-5] < week: d = load("weeks/" + f, {}); last[d["theme"]] = max(last.get(d["theme"], ""), f[:-5])
    themes = {t[0]: t for t in THEMES}
    asked = load("themes.json", {}).get(week)   # {"2027-02-14": "Flowers"} picks one by name
    if asked: order = [themes[asked]]
    else:
        fits = [t for t in THEMES if month in t[1] or not t[1]]
        recent = lambda t: last.get(t[0], "")
        order = sorted(fits, key=lambda t: (recent(t), not t[1], hashlib.sha256((week + t[0]).encode()).digest()))
    for t in order:
        files, per, n = set(), Counter(), 0
        for w in pool:
            if w["id"] in used or w["file"] in files or per[w["artist"]] >= PER_ARTIST or not matches(t, w): continue
            if w["artist"] != "Unknown artist": per[w["artist"]] += 1
            files.add(w["file"]); n += 1
        if n >= need: return t
        print(f"{t[0]}: only {n} left, need {need}")
    raise SystemExit("no theme has enough paintings left; widen the pool or add themes")


def ids_of(data): return data["ids"] if "ids" in data else [a["id"] for a in data["art"]]


def resolve(data):
    """A week can be just {"week", "theme", "ids"}: look the paintings up, in the same order. All of them must check out."""
    if "ids" not in data: return data["art"]
    ids, got, fix = data["ids"], {}, data.get("adjust", {})   # adjust: {"Q1": {"focus": [x, y], "trim": [l, t, r, b]}}
    if len(set(ids)) != len(ids): raise SystemExit("the same painting is listed twice")
    for n in range(0, len(ids), 50):
        d = api("www.wikidata.org", action="wbgetentities", props="claims", ids="|".join(ids[n:n + 50]))
        for q, e in d.get("entities", {}).items():
            made = best(e, "P571"); by = best(e, "P170")
            got[q] = dict(id=q, file=(best(e, "P18") or "").replace("_", " "), year=made["time"][1:5] if made else "", artist_id=by["id"] if by else "")
    people = sorted({w["artist_id"] for w in got.values() if w["artist_id"]})
    for n in range(0, len(people), 50):
        d = api("www.wikidata.org", action="wbgetentities", props="claims", ids="|".join(people[n:n + 50]))
        for w in got.values():
            died = best(d.get("entities", {}).get(w["artist_id"], {}), "P570")
            if died: w["died"] = died["time"][1:5]
    names = labels(set(got) | set(people)); files = [w["file"] for w in got.values() if w["file"]]; info = {}
    for n in range(0, len(files), 50):
        info.update(image_info(files[n:n + 50]))
    out, bad = [], []
    for q in ids:
        w = got.get(q); f = w and (info.get(w["file"]) or info.get(w["file"][:1].upper() + w["file"][1:]))
        if not f: bad.append((q, "no picture")); continue
        w.setdefault("died", ""); w["title"], w["artist"] = names.get(q, ""), names.get(w["artist_id"], "Unknown artist")
        w.update(w=f["width"], h=f["height"], bytes=f["size"], url=f["url"], thumb=f.get("thumburl"),
                 licence=f.get("extmetadata", {}).get("LicenseShortName", {}).get("value", ""), **fix.get(q, {}))
        why = usable(w)
        if why in ("shape", "too small") and q in data.get("loose", []) and 1.35 <= w["w"] / w["h"] <= 2.4 and w["w"] >= 1920: why = None
        if why or not w["title"]: bad.append((q, why or "no title"))
        out.append(w)
    if bad: raise SystemExit(f"these paintings don't pass: {bad}")
    return out


def used_ids():
    h = load("history.json", {})
    used = set(h.get("shown", {})) | set(h.get("rejected", []))
    for f in week_files():
        used |= set(ids_of(load("weeks/" + f, {})))
    return used


def favorites(week):
    return [f if isinstance(f, str) else f["id"] for f in load("favorites.json", []) if isinstance(f, str) or f["week"] == week]


def choose(pool, week, used, count=COUNT, spare=SPARE):
    """Favorites first, then the most famous unseen paintings that fit the week's theme."""
    faves = favorites(week); by = {w["id"]: w for w in pool}
    missing = [q for q in faves if q not in by]
    if missing: print("favorites not in the pool:", missing)
    picks, per = [by[q] for q in faves if q in by], Counter()
    s = special_for(week)
    if s and week not in load("themes.json", {}):
        got = special_picks(s, pool, used | {w["id"] for w in picks}, count + spare - len(picks))
        if len(got) >= HERITAGE_MIN: return s, picks + got
        print(f"{s}: only {len(got)} pictures, using an ordinary theme")
    h = heritage_for(week)
    if h and week not in load("themes.json", {}):
        got = heritage_picks(h, pool, used | {w["id"] for w in picks}, count + spare - len(picks))
        if len(got) >= HERITAGE_MIN: return h[0], picks + got
        print(f"{h[0]}: only {len(got)} pictures, using an ordinary theme")
    pool = [w for w in pool if not any(x[3] and of_heritage(x, w) for x in HERITAGE.values())]   # keep the scarce ones
    theme = theme_for(week, pool, used | {w["id"] for w in picks}, count + spare - len(picks))
    taken = used | {w["id"] for w in picks}; files = {w["file"] for w in picks}
    for w in pool:
        if len(picks) >= count + spare: break
        if w["id"] in taken or w["file"] in files or per[w["artist"]] >= PER_ARTIST or not matches(theme, w): continue
        if w["artist"] != "Unknown artist": per[w["artist"]] += 1
        files.add(w["file"]); picks.append(w)
    return theme[0], picks


def draft(week):
    week_start(week)
    name, picks = choose(load("pool.json", []), week, used_ids())
    from PIL import Image, ImageDraw
    d = p("review", week); os.makedirs(d, exist_ok=True)
    good = []
    for w in picks:
        try:
            im = picture(w, 1280, 720); good.append(w)
            im.save(os.path.join(d, w["id"] + ".jpg"), quality=85)
        except Exception as e: print("left out", w["id"], w["title"], repr(e))
    save(f"review/{week}/draft.json", dict(week=week, theme=name, art=good))
    for n in range(0, len(good), 12):
        sheet = Image.new("RGB", (3 * 640, 4 * 390), "white"); dr = ImageDraw.Draw(sheet)
        for k, w in enumerate(good[n:n + 12]):
            with Image.open(os.path.join(d, w["id"] + ".jpg")) as im:
                sheet.paste(im.resize((636, 358)), (k % 3 * 640, k // 3 * 390))
            t = f"{w['id']} {w['title']} - {w['artist']}"[:95]
            dr.text((k % 3 * 640 + 4, k // 3 * 390 + 364), t.encode("ascii", "replace").decode(), fill="black")
        sheet.save(os.path.join(d, f"sheet-{n // 12 + 1:02}.jpg"), quality=88)
    print(week, name, len(good), "to look at")


def approve(week, bad):
    dr = load(f"review/{week}/draft.json", None)
    if not dr: raise SystemExit("draft that week first")
    bad = {b for b in bad if b}
    unknown = bad - {w["id"] for w in dr["art"]}
    if unknown: raise SystemExit(f"not in this draft: {sorted(unknown)}")
    keep = [w for w in dr["art"] if w["id"] not in bad][:COUNT]
    small = {special_for(week), (heritage_for(week) or [None])[0]} - {None}
    need = min(COUNT, HERITAGE_MIN) if dr["theme"] in small else COUNT
    if len(keep) < need: raise SystemExit(f"only {len(keep)} left; {need} needed. Nothing saved.")
    h = load("history.json", {}); h["rejected"] = sorted(set(h.get("rejected", [])) | bad)
    h.setdefault("shown", {}).update({w["id"]: week for w in keep})
    save(f"weeks/{week}.json", dict(week=week, theme=dr["theme"], art=keep)); save("history.json", h)
    print(week, "locked with", len(keep), "paintings;", len(bad), "turned down")


# ---------------------------------------------------------------- pictures
def fetch_original(w, need):
    cache = p("cache", w["id"] + ".img")
    if not os.path.exists(cache):
        os.makedirs(p("cache"), exist_ok=True)
        wide = w["w"] / w["h"] > 16 / 9 and w["bytes"] < 60e6 and w["w"] * w["h"] < 2.5e8
        data = get(w["url"] if need > 1300 and (wide or w["w"] <= 3840) else (w.get("thumb") or w["url"]))
        with open(cache + ".part", "wb") as f: f.write(data)
        os.replace(cache + ".part", cache); time.sleep(float(os.environ.get("ART_PAUSE", "2")))
    return cache


def picture(w, W, H):
    from PIL import Image, ImageCms
    Image.MAX_IMAGE_PIXELS = 300_000_000
    im = Image.open(fetch_original(w, W)); im.draft("RGB", (W, H)); icc = im.info.get("icc_profile"); im = im.convert("RGB")
    if icc:
        try: im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"))
        except Exception: pass
    l, t, r, b = w.get("trim", (0, 0, 0, 0))
    im = im.crop((round(im.width * l), round(im.height * t), round(im.width * (1 - r)), round(im.height * (1 - b))))
    s = min(im.width / W, im.height / H); cw, ch = W * s, H * s; fx, fy = w.get("focus", (.5, .45))
    x, y = max(0, (im.width - cw) * fx), max(0, (im.height - ch) * fy)
    return im.resize((W, H), Image.LANCZOS, box=(x, y, min(im.width, x + cw), min(im.height, y + ch)))


def encode(im, limit):
    for q in (90, 86, 82, 77, 72, 65):
        b = io.BytesIO(); im.save(b, "JPEG", quality=q, optimize=True)   # baseline: Roku can't show progressive ones well
        if b.tell() <= limit: break
    return b.getvalue()


def publish(now=None):
    """Builds the whole site. Any problem stops it before anything goes live, so the last good site stays up."""
    from PIL import Image
    now = now or this_week(); live = os.environ.get("ART_LIVE", "").rstrip("/"); sets = []
    ready = [f[:-5] for f in week_files()]
    weeks = [w for w in ready if w == now] + [w for w in ready if w > now][:1]   # this week, and the next one waiting
    if now not in weeks and any(w < now for w in ready):   # queue ran dry: keep the newest set up rather than nothing
        weeks = [w for w in ready if w < now][-1:] + weeks
        print("WARNING: no set for this week; keeping", weeks[0])
    if not weeks: raise SystemExit("no weeks are approved")
    for week in weeks:
        data = load(f"weeks/{week}.json", None); art = []; works = resolve(data)
        if not min(COUNT, HERITAGE_MIN) <= len(works) <= COUNT: raise SystemExit(f"{week} has {len(works)} paintings")
        for w in works:
            entry = dict(id=w["id"], title=w["title"], artist=w["artist"], year=w["year"]); im = None
            for size, (W, H, limit) in SIZES.items():
                rel = f"{week}/{size}/{w['id']}.jpg"; out = p("site", rel); os.makedirs(os.path.dirname(out), exist_ok=True)
                blob = None
                if os.path.exists(out):   # finished earlier in this run, or in a run that was cut short
                    with open(out, "rb") as f: blob = f.read()
                else:   # already on the website, maybe under the week this set was first published as ("was")
                    for old in filter(None, [week, data.get("was")]):
                        had = p("site", f"{old}/{size}/{w['id']}.jpg")
                        try:
                            if os.path.exists(had):
                                with open(had, "rb") as f: blob = f.read()
                            elif live: blob = get(f"{live}/{old}/{size}/{w['id']}.jpg", 2)
                        except Exception: pass
                        if blob: break
                if not blob:
                    im = im or picture(w, 3840, 2160)
                    blob = encode(im if W == 3840 else im.resize((W, H), Image.LANCZOS), limit)
                with Image.open(io.BytesIO(blob)) as check:
                    check.load()
                    if check.size != (W, H): raise SystemExit(f"{rel} is {check.size}")
                with open(out + ".part", "wb") as f: f.write(blob)
                os.replace(out + ".part", out)
                entry[size] = dict(file=rel, bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest())
            art.append(entry); print(week, len(art), w["id"], w["title"], flush=True)
            c = p("cache", w["id"] + ".img")
            if os.path.exists(c): os.remove(c)
        sets.append(dict(week=week, starts=week_start(week), theme=data["theme"], art=art))
    for d in os.listdir(p("site")):   # pictures of weeks no longer listed
        if re.fullmatch(r"\d{4}-\d\d-\d\d", d) and d not in weeks: shutil.rmtree(p("site", d))
    total = sum(a[s]["bytes"] for x in sets for a in x["art"] for s in SIZES)
    if total > 950e6: raise SystemExit(f"{total / 1e6:.0f} MB is over the 1 GB site limit")
    save("site/art.json", dict(version=1, sets=sets))
    with open(p("site", "index.html"), "w") as f: f.write("<!doctype html><meta charset=utf-8><meta name=robots content=noindex><title>TV art</title><p>Public domain paintings for a picture frame.")
    print("ready:", [(s["week"], len(s["art"])) for s in sets], f"{total / 1e6:.0f} MB")


if __name__ == "__main__":
    c, a = sys.argv[1], sys.argv[2:]
    {"list": lambda: make_list(int(a[0]) if a else 2), "draft": lambda: draft(a[0]),
     "approve": lambda: approve(a[0], a[1].split(",") if len(a) > 1 else []), "publish": lambda: publish(*a)}[c]()
