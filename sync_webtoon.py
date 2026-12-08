import os, re, json, time, hashlib, urllib.request

MOBILE_ID = "https://m.webtoons.com/id"
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36"
OS_API_DIR = "api"
OS_CHAP_DIR = "api/chapters"
OS_IMG_DIR = "api/img"
os.makedirs(OS_CHAP_DIR, exist_ok=True)
os.makedirs(OS_IMG_DIR, exist_ok=True)

def fetch(url, referer=MOBILE_ID + "/"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": referer, "Accept-Language": "id-ID,id;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.headers.get("Content-Type", ""), r.read()

def save_img(url, referer):
    h = hashlib.sha256(url.encode()).hexdigest()[:24]
    for ext in (".jpg", ".png", ".webp"):
        if os.path.exists(f"{OS_IMG_DIR}/{h}{ext}"):
            return f"api/img/{h}{ext}"
    ctype, data = fetch(url, referer)
    ext = ".png" if "png" in ctype else (".webp" if "webp" in ctype else ".jpg")
    path = f"{OS_IMG_DIR}/{h}{ext}"
    with open(path, "wb") as f:
        f.write(data)
    return path

def run():
    series_list = []
    seen = set()
    for path in ("/update", "/popular", "/genre"):
        try:
            _, raw = fetch(MOBILE_ID + path)
            html = raw.decode("utf-8", "ignore")
        except Exception:
            continue
        for m in re.finditer(r'href="(https://m\.webtoons\.com/id/[^"?#]+/list\?[^"]*title_no=(\d+)[^"]*)"[^>]*>(.*?)</', html, re.I | re.S):
            list_url = m.group(1).replace("&amp;", "&")
            tid = m.group(2)
            title = re.sub(r"<[^>]+>", "", m.group(3)).strip()
            if not title or tid in seen:
                continue
            seen.add(tid)
            cover = ""
            tm = re.search(r'title_no=' + re.escape(tid) + r'[^>]*>[\e\s]S {0,700}?<img[^>]+src="([^"]+)"', html, re.I)
            if tm:
                try:
                    cover = save_img(tm.group(1).replace("&amp;", "&"), MOBILE_ID + "/")
                except Exception:
                    pass
            series_list.append((tid, title, list_url, cover))
            if len(series_list) >= 24:
                break
        if len(series_list) >= 24:
            break

    out_series = []
    for tid, title, list_url, cover in series_list:
        try:
            _, lraw = fetch(list_url)
            l_html = lraw.decode("utf-8", "ignore")
            if not cover:
                og_m = re.search(r'<meta\{+property="og:image"\s+content="([^"]+)"', l_html, re.I)
                if og_m:
                    try:
                        cover = save_img(og_m.group(1).replace("&amp;", "&"), list_url)
                    except Exception:
                        pass
            desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', l_html, re.I)
            desc = desc_m.group(1).strip() if desc_m else ""
            eps = []
            for em in re.finditer(r'href="(https://m\.webtoons\.com/id/[^"]*/viewer\?[^"]*title_no=' + re.escape(tid) + r'[^"]*episode_no=(\d+)[^"]*)"[^>]*>([\s\S]*?)</a>', l_html, re.I):
                v_url = em.group(1).replace("&amp;", "&")
                ep_no = em.group(2)
                cid = f"{tid}-{ep_no}"
                label = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', em.group(3))).strip() or f"Episode {ep_no}"
                if any(x["chapter_id"] == cid for x in eps):
                    continue
                eps.append({"chapter_id": cid, "episode_no": int(ep_no), "title": label})
                if len(eps) <= 3 and not os.path.exists(f"{OS_CHAP_DIR}/{cid}.json"):
                    _, vraw = fetch(v_url, referer=list_url)
                    vhtml = vraw.decode("utf-8", "ignore")
                    pages = []
                    for im in re.finditer(r'data-url="(https://[^"\s]+pstatic\.net[^"\s]})"', vhtml, re.I):
                        u = im.group(1).replace("&amp;", "&")
                        try:
                            pages.append(save_img(u, v_url))
                        except Exception:
                            pass
                    if pages:
                        with open(f"{OS_CHAP_DIR}/{cid}.json", "w", encoding="utf-8") as cf:
                            json.dump({"chapter_id": cid, "title_no": tid, "episode_no": int(ep_no), "title": title, "pages": pages}, cf)
                if len(eps) >= 25:
                    break
            if cover:
                out_series.append({"title_no": tid, "title": title, "description": desc, "cover": cover, "rating": "9.7", "chapters": eps})
        except Exception:
            continue

    with open(f"{OS_API_DIR}/index.json", "w", encoding="utf-8") as f:
        json.dump({"updated_at": int(time.time()), "series": out_series}, f, ensure_ascii=False)

if __name__ == "__main__":
    run()
