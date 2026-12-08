#!/usr/bin/env python3
import hashlib
import html as htmllib
import json
import os
import re
import shutil
import time
import urllib.request

BASE_WEBTOON = "https://m.webtoons.com/id"
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36"

REPO_DIR = os.path.expanduser("~/fahmzy-manga-api")
API_DIR = os.path.join(REPO_DIR, "api")
REGION_DIR = os.path.join(API_DIR, "by_region")
SERIES_DIR = os.path.join(API_DIR, "series")
CHAP_DIR = os.path.join(API_DIR, "chapters")
IMG_DIR = os.path.join(API_DIR, "img")

LOCAL_PROFILE_CANDIDATES = [
    "/sdcard/Download/apkgacor/FAHMZY_MANGA_WEB/public/img/fahmzy_profile.png",
    "/sdcard/Download/apkgacor/FAHMZY_MANGA_WEB/img/fahmzy_profile.png",
]

for d in (REGION_DIR, SERIES_DIR, CHAP_DIR, IMG_DIR):
    os.makedirs(d, exist_ok=True)


def log(step, msg):
    print(f"[{step}] {msg}", flush=True)


def clean_text(raw):
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = htmllib.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def slugify(title, tid):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{s[:45]}-{tid}" if s else f"komik-{tid}"


def detect_region(title, desc, url):
    blob = f"{title} {desc} {url}".lower()
    if any(k in blob for k in ("indonesia", "nusantara", "jakarta", "bandung", "warkop", "pocong", "kuntilanak", "silat", "lokal", "si juki", "tahilalats", "bima")):
        return "indo"
    if any(k in blob for k in ("murim", "hunter", "dungeon", "tower", "gate", "seoul", "chaebol", "manhwa", "reincarnat", "regres", "solo leveling", "lookism")):
        return "korea"
    if any(k in blob for k in ("shonen", "shounen", "isekai", "manga", "tokyo", "sensei", "samurai", "shinobi", "otaku", "senpai", "demon", "titan")):
        return "jepang"
    if any(k in blob for k in ("cultivat", "immortal", "sect", "martial", "dao", "jianghu", "xianxia", "wuxia", "emperor", "manhua", "tian", "soul land")):
        return "china"
    m = re.search(r"title_no=(\d+)", url)
    num = int(m.group(1)) if m else 0
    return "korea" if num % 2 == 0 else "indo"


def fetch(url, referer=BASE_WEBTOON + "/"):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Referer": referer,
            "Accept-Language": "id-ID,id;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.headers.get("Content-Type", ""), resp.read()


def save_image(url, referer):
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    for ext in (".jpg", ".png", ".webp"):
        existing = os.path.join(IMG_DIR, digest + ext)
        if os.path.isfile(existing):
            return f"api/img/{digest}{ext}"
    ctype, data = fetch(url, referer=referer)
    if len(data) < 200:
        raise ValueError("Gambar terlalu kecil / kosong")
    if "png" in ctype.lower():
        ext = ".png"
    elif "webp" in ctype.lower():
        ext = ".webp"
    else:
        ext = ".jpg"
    out_path = os.path.join(IMG_DIR, digest + ext)
    with open(out_path, "wb") as f:
        f.write(data)
    return f"api/img/{digest}{ext}"


def sync_profile_image():
    target = os.path.join(IMG_DIR, "fahmzy_profile.png")
    for src in LOCAL_PROFILE_CANDIDATES:
        if os.path.isfile(src):
            shutil.copy2(src, target)
            log("PROFIL", f"Gambar profil disalin dari {src}")
            return "api/img/fahmzy_profile.png"
    return ""


def extract_title_for_tid(html, tid, fallback_html):
    idx = html.find(f"title_no={tid}")
    if idx != -1:
        chunk = html[max(0, idx - 300): min(len(html), idx + 1200)]
        for pat in (
            r'<p[^>]*class="[^"]*subj[^"]*"[^>]*>(.*?)</p>',
            r'<strong[^>]*class="[^"]*title[^"]*"[^>]*>(.*?)</strong>',
            r'<img[^>]+alt="([^"]{2,100})"',
        ):
            m = re.search(pat, chunk, re.I | re.S)
            if m:
                cand = clean_text(m.group(1))
                if cand.upper() not in ("UP", "BARU", "NEW", ""):
                    return cand

    fb_clean = clean_text(fallback_html)
    if fb_clean.upper() not in ("UP", "BARU", "NEW", ""):
        return fb_clean
    return ""


def collect_series():
    log("1/4", "Mengambil katalog komik dari Webtoon Indonesia...")
    seen = set()
    candidates = []

    for sub in ("/ranking", "/genre", "/originals"):
        try:
            _, raw = fetch(BASE_WEBTOON + sub)
            html = raw.decode("utf-8", errors="ignore")
            for m in re.finditer(
                r'href="([^"]*?/list\?[^"]*title_no=(\d+)[^"]*)"[^>]*>(.*?)</',
                html,
                re.I | re.S,
            ):
                raw_url = htmllib.unescape(m.group(1))
                if raw_url.startswith("/"):
                    list_url = "https://m.webtoons.com" + raw_url
                elif raw_url.startswith("http"):
                    list_url = raw_url
                else:
                    continue

                tid = m.group(2)
                if tid in seen:
                    continue

                title = extract_title_for_tid(html, tid, m.group(3))
                if not title or len(title) < 2:
                    continue
                seen.add(tid)

                cover_url = ""
                tm = re.search(
                    r"title_no=" + re.escape(tid) + r'[^>]*>[\s\S]{0,800}?<img[^>]+src="([^"]+)"',
                    html,
                    re.I,
                )
                if tm:
                    cover_url = htmllib.unescape(tm.group(1))

                candidates.append((tid, title, list_url, cover_url))
                if len(candidates) >= 36:
                    break
        except Exception as e:
            log("WARN", f"Lewati {sub}: {e}")
        if len(candidates) >= 36:
            break

    log("1/4", f"Terkumpul {len(candidates)} judul komik")
    return candidates


def extract_episodes(lhtml, tid):
    eps = []
    seen_ep = set()
    # Tangkap semua link viewer yang memiliki episode_no= (baik absolut maupun relatif)
    for em in re.finditer(
        r'href="([^"]*viewer\?[^"]*episode_no=(\d+)[^"]*)"[^>]*>([\s\S]*?)</a>',
        lhtml,
        re.I,
    ):
        v_url = htmllib.unescape(em.group(1))
        if v_url.startswith("/"):
            v_url = "https://m.webtoons.com" + v_url
        if "title_no=" in v_url and f"title_no={tid}" not in v_url:
            continue
        ep_no = int(em.group(2))
        if ep_no in seen_ep:
            continue
        seen_ep.add(ep_no)
        cid = f"{tid}-{ep_no}"
        label = clean_text(em.group(3))
        if not label or label.upper() in ("UP", "BARU", "NEW"):
            label = f"Episode {ep_no}"
        eps.append({
            "chapter_id": cid,
            "episode_no": ep_no,
            "title": label,
            "_v_url": v_url,
        })
    return eps


def extract_pages(vhtml):
    urls = []
    for im in re.finditer(
        r'(?:data-url|src)="(https://[^"\s]+(?:pstatic\.net|webtoon-phinf)[^"\s]+)"',
        vhtml,
        re.I,
    ):
        u = htmllib.unescape(im.group(1))
        if u not in urls:
            urls.append(u)
    return urls


def run():
    profile_rel = sync_profile_image()
    candidates = collect_series()

    by_region = {"indo": [], "korea": [], "jepang": [], "china": []}
    all_series = []

    log("2/4", "Memproses semua judul, negara, cover, episode, dan panel...")
    for idx, (tid, title, list_url, cover_url) in enumerate(candidates, start=1):
        try:
            _, lraw = fetch(list_url)
            lhtml = lraw.decode("utf-8", errors="ignore")

            h1_m = re.search(r'<h1[^>]*class="[^"]*subj[^"]*"[^>]*>(.*?)</h1>', lhtml, re.I | re.S)
            if h1_m:
                h1_txt = clean_text(h1_m.group(1))
                if h1_txt:
                    title = h1_txt

            desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', lhtml, re.I)
            desc = clean_text(desc_m.group(1)) if desc_m else ""

            if not cover_url:
                og_m = re.search(r'<meta\s+property="og:image"\s+content="([^"]+)"', lhtml, re.I)
                if og_m:
                    cover_url = htmllib.unescape(og_m.group(1))

            cover_rel = ""
            if cover_url:
                try:
                    cover_rel = save_image(cover_url, BASE_WEBTOON + "/")
                except Exception:
                    cover_rel = ""

            region = detect_region(title, desc, list_url)
            slug = slugify(title, tid)

            raw_eps = extract_episodes(lhtml, tid)
            clean_eps = []
            saved_panels = 0

            for e_idx, ep in enumerate(raw_eps[:30], start=1):
                cid = ep["chapter_id"]
                ep_no = ep["episode_no"]
                label = ep["title"]
                v_url = ep["_v_url"]
                clean_eps.append({
                    "chapter_id": cid,
                    "episode_no": ep_no,
                    "title": label,
                })

                chap_file = os.path.join(CHAP_DIR, f"{cid}.json")
                if e_idx <= 3 and not os.path.isfile(chap_file):
                    try:
                        _, vraw = fetch(v_url, referer=list_url)
                        vhtml = vraw.decode("utf-8", errors="ignore")
                        pages = []
                        for p_url in extract_pages(vhtml)[:25]:
                            try:
                                pages.append(save_image(p_url, v_url))
                            except Exception:
                                pass
                        if pages:
                            saved_panels += len(pages)
                            with open(chap_file, "w", encoding="utf-8") as cf:
                                json.dump(
                                    {
                                        "chapter_id": cid,
                                        "title_no": tid,
                                        "slug": slug,
                                        "region": region,
                                        "episode_no": ep_no,
                                        "title": title,
                                        "episode_title": label,
                                        "pages": pages,
                                    },
                                    cf,
                                    ensure_ascii=False,
                                )
                    except Exception:
                        pass

            entry = {
                "title_no": tid,
                "slug": slug,
                "title": title,
                "region": region,
                "description": desc,
                "cover": cover_rel,
                "rating": "9.8",
                "chapters": clean_eps,
            }

            series_folder = os.path.join(SERIES_DIR, slug)
            os.makedirs(series_folder, exist_ok=True)
            with open(os.path.join(series_folder, "meta.json"), "w", encoding="utf-8") as sf:
                json.dump(entry, sf, ensure_ascii=False, indent=2)

            all_series.append(entry)
            by_region[region].append(entry)
            log("ITEM", f"[{idx}/{len(candidates)}] {title} -> {region.upper()} | ep: {len(clean_eps)} | panel: {saved_panels}")
        except Exception as e:
            log("SKIP", f"Lewati {title} ({tid}): {e}")

    log("3/4", "Menyimpan index utama dan file terpisah per negara...")
    index_payload = {
        "updated_at": int(time.time()),
        "profile_image": profile_rel,
        "regions": {k: len(v) for k, v in by_region.items()},
        "series": all_series,
    }
    with open(os.path.join(API_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index_payload, f, ensure_ascii=False)

    for reg, items in by_region.items():
        with open(os.path.join(REGION_DIR, f"{reg}.json"), "w", encoding="utf-8") as rf:
            json.dump({"region": reg, "total": len(items), "series": items}, rf, ensure_ascii=False)
        log("NEGARA", f"api/by_region/{reg}.json -> {len(items)} judul")

    log("SELESAI", f"Total {len(all_series)} judul tersusun rapi di {API_DIR}")


if __name__ == "__main__":
    run()
