#!/usr/bin/env python3
"""遊戯王OCG公式サイトから発売予定を取る（静的HTMLだけを読む）。
商品一覧ページは img.yugioh-card.com から読み込まれてこの環境では開けないため、
トップページの発売バナー（商品コード）→各商品ページ（名前・発売日・価格）の順にたどる。
出力: {"fetched_at":..., "items":[{card_type, product_name, release_date, list_price?, official_url}]} を標準出力へ。
ラッシュデュエルは公式の別サイトなので含まれない。
"""
import json, re, sys, time, datetime, urllib.request, html

BASE = "https://www.yugioh-card.com/japan/"
UA = "tcg-miyazaki-collector (personal use)"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "ignore")

def codes_in(t):
    return re.findall(r'href="(?:/japan/|(?:\.\./)*)?products/([0-9a-z_]+)/"', t)

def parse(code, t):
    title = re.search(r"<title>(.*?)</title>", t, re.S)
    if not title: return None
    name = html.unescape(title.group(1)).split("|")[0].strip()
    name = re.sub(r"^遊戯王OCGデュエルモンスターズ\s*", "", name).strip()
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    body = re.sub(r"<[^>]+>", " ", body); body = html.unescape(re.sub(r"\s+", " ", body))
    # ページ本文でその商品の名前の直後にある発売日・価格を使う（サイドバーの他商品と混ざらないように）
    i = body.find(name.split(" ")[0]) if name else 0
    seg = body[body.find(name):] if name and name in body else body
    d = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", seg)
    if not d: return None
    date = f"{int(d.group(1)):04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d}"
    after = seg[d.end():d.end() + 1500]
    p = re.search(r"([\d,]+)円（本体", after)
    item = {"card_type": "yugioh", "product_name": name, "release_date": date,
            "official_url": f"{BASE}products/{code}/"}
    og = re.search(r'property="og:image"\s+content="([^"]+)"', t)
    if og: item["image_url"] = og.group(1)
    if p: item["list_price"] = int(p.group(1).replace(",", ""))
    return item

def main():
    today = datetime.date.today()
    seen, todo, items = set(), codes_in(get(BASE)), []
    queue = list(dict.fromkeys(todo))
    while queue and len(seen) < 25:
        c = queue.pop(0)
        if c in seen: continue
        seen.add(c)
        try: t = get(f"{BASE}products/{c}/")
        except Exception as e:
            print(f"skip {c}: {e}", file=sys.stderr); continue
        it = parse(c, t)
        if it:
            items.append(it)
            for n in codes_in(t):
                if n not in seen and n not in queue: queue.append(n)
        time.sleep(1)
    cutoff = (today - datetime.timedelta(days=14)).isoformat()
    items = [i for i in items if i["release_date"] >= cutoff]
    items.sort(key=lambda i: i["release_date"])
    json.dump({"fetched_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "items": items},
              sys.stdout, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
