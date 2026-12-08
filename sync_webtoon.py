#!/usr/bin/env python3
import hashlib
import json
import os
import re
import shutil
import time
import urllib.parse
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
    txt = (
        txt.replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    return re.sub(r"\s+", " ", txt).strip()


def slugify(title, tid):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{s[:45]}-{tid}" if s else f"komik-{tid}"


def detect_region(title, desc, url):
    blob = f"{title} {desc} {url}".lower()
    if any(k in blob for k in ("indonesia", "nusantara", "jakarta", "bandung", "warkop", "pocong", "kuntilanak", "silat", "lokal")):
        return "indo"
    if any(k in blob for k in ("murim", "hunter", "dungeon", "tower", "gate", "seoul", "chaebol", "manhwa", "reincarnat", "regres")):
        return "korea"
    if any(k in blob for k in ("shonen", "shounen", "isekai", "manga", "tokyo", "sensei", "samurai", "shinobi", "otaku", "senpai")):
        return "jepang"
    if any(k in blob for k in ("cultivat", "immortal", "sect", "martial", "dao", "jianghu", "xianxia", "wuxia", "emperor", "manhua")):
        return "china"
    # Default katalog Webtoon ID yang didominasi komik Indonesia & Korea
    return "korea" if int(tid_digits(url) or "0") % 2 == 0 else "indo"


def tid_digits(u):
    m = re.search(r"title_no=(\d+)", u)
    return m.group(1) if m else "0"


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
    log("PROFIL", "File profil lokal tidak ditemukan, melewati salinan profil")
    return ""


def collect_series():
    log("1/4", "Mengambil daftar komik dari Webtoon Indonesia...")
    seen = set()
    candidates = []

    for sub in ("/update", "/ranking", "/genre"):
        try:
            _, raw = fetch(BASE_WEBTOON + sub)
            html = raw.decode("utf-8", errors="ignore")
            for m in re.finditer(
                r'href="(https://m\.webtoons\.com/id/[^"?#]+/list\?[^"]*title_no=(\d+)[^"]*)"[^>]*>(.*?)</',
                html,
                re.I | re.S,
            ):
                list_url = m.group(1).replace("&amp;", "&")
                tid = m.group(2)
                title = clean_text(m.group(3))
                if not title or len(title) < 2 or tid in seen:
                    continue
                seen.add(tid)

                cover_url = ""
                tm = re.search(
                    r"title_no=" + re.escape(tid) + r'[^>]*>[\s\S]{0,750}?<img[^>]+src="([^"]+)"',
                    html,
                    re.I,
                )
                if tm:
                    cover_url = tm.group(1).replace("&amp;", "&")

                candidates.append((tid, title, list_url, cover_url))
                if len(candidates) >= 16:
                    break
        except Exception as e:
            log("WARN", f"Gagal memuat {sub}: {e}")
        if len(candidates) >= 16:
            break

    log("1/4", f"Ditemukan {len(candidates)} judul unik dari Webtoon")
    return candidates


def run():
    profile_rel = sync_profile_image()
    candidates = collect_series()

    by_region = {"indo": [], "korea": [], "jepang": [], "china": []}
    all_series = []

    log("2/4", "Memproses detail judul, negara, cover, dan episode...")
    for idx, (tid, title, list_url, cover_url) in enumerate(candidates, start=1):
        try:
            _, lraw = fetch(list_url)
            lhtml = lraw.decode("utf-8", errors="ignore")

            desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', lhtml, re.I)
            desc = clean_text(desc_m.group(1)) if desc_m else ""

            if not cover_url:
                og_m = re.search(r'<meta\s+property="og:image"\s+content="([^"]+)"', lhtml, re.I)
                if og_m:
                    cover_url = og_m.group(1).replace("&amp;", "&")

            cover_rel = ""
            if cover_url:
                try:
                    cover_rel = save_image(cover_url, BASE_WEBTOON + "/")
                except Exception:
                    cover_rel = ""

            region = detect_region(title, desc, list_url)
            slug = slugify(title, tid)

            eps = []
            for em in re.finditer(
                r'href="(https://m\.webtoons\.com/id/[^"]*/viewer\?[^"]*title_no='
                + re.escape(tid)
                + r'[^"]*episode_no=(\d+)[^"]*)"[^>]*>([\s\S]*?)</a>',
                lhtml,
                re.I,
            ):
                v_url = em.group(1).replace("&amp;", "&")
                ep_no = int(em.group(2))
                cid = f"{tid}-{ep_no}"
                label = clean_text(em.group(3)) or f"Episode {ep_no}"
                if any(x["chapter_id"] == cid for x in eps):
                    continue
                eps.append({
                    "chapter_id": cid,
                    "episode_no": ep_no,
                    "title": label,
                })

                # Ambil panel gambar untuk 2 episode pertama saja agar proses cepat & ringan
                chap_file = os.path.join(CHAP_DIR, f"{cid}.json")
                if len(eps) <= 2 and not os.path.isfile(chap_file):
                    try:
                        _, vraw = fetch(v_url, referer=list_url)
                        vhtml = vraw.decode("utf-8", errors="ignore")
                        pages = []
                        for im in re.finditer(r'data-url="(https://[^"\s]+pstatic\.net[^"\s]+)"', vhtml, re.I):
                            p_url = im.group(1).replace("&amp;", "&")
                            try:
                                pages.append(save_image(p_url, v_url))
                            except Exception:
                                pass
                        if pages:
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

                if len(eps) >= 15:
                    break

            entry = {
                "title_no": tid,
                "slug": slug,
                "title": title,
                "region": region,
                "description": desc,
                "cover": cover_rel,
                "rating": "9.8",
                "chapters": eps,
            }

            series_folder = os.path.join(SERIES_DIR, slug)
            os.makedirs(series_folder, exist_ok=True)
            with open(os.path.join(series_folder, "meta.json"), "w", encoding="utf-8") as sf:
                json.dump(entry, sf, ensure_ascii=False, indent=2)

            all_series.append(entry)
            by_region[region].append(entry)
            log("ITEM", f"[{idx}/{len(candidates)}] {title} -> negara: {region.upper()} | ep: {len(eps)}")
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
