"""DB から自分用サイト（1枚のHTML）を生成する（設計書 [E] の最小版）。

出力は claude.ai の Artifact として公開する前提で、<!doctype>/<html>/<head>/<body> を書かない。
状態（受付中・まもなく締切・要確認など）はページを開いた時刻で計算し直すので、
ビルドの間隔があいても表示は正しく保たれる。
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from . import db

IMG_DIR = Path(__file__).resolve().parent.parent / "assets" / "product_images"


def _thumb(url: str | None) -> str | None:
    """公式サイトの商品画像を、自分用に小さなサムネイルにして手元に置き、data URI で返す。
    取れなければ None（画面側は紋章の表示に戻る）。個人利用の範囲で、再配布はしない。"""
    if not url:
        return None
    import base64, hashlib, io, urllib.request
    f = IMG_DIR / (hashlib.sha1(url.encode()).hexdigest()[:16] + "_360b.webp")
    if not f.exists():
        try:
            from PIL import Image
            req = urllib.request.Request(url, headers={"User-Agent": "tcg-miyazaki-collector (personal use)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                im = Image.open(io.BytesIO(r.read()))
            if im.mode in ("RGBA", "LA", "P") and "transparency" in im.info or im.mode in ("RGBA", "LA"):
                im = im.convert("RGBA")
                bb = im.getchannel("A").getbbox()      # 透明な余白を切り落として、商品が枠いっぱいに出るようにする
                if bb:
                    im = im.crop(bb)
            else:
                im = im.convert("RGB")
                w, h = im.size
                if all(min(im.getpixel(c)) > 240 for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))):
                    # 四隅が白い画像は、外側の白い背景だけを透明にする（商品の中の白は残す）
                    from PIL import ImageDraw
                    im = im.convert("RGBA")
                    for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
                        ImageDraw.floodfill(im, c, (255, 255, 255, 0), thresh=24)
                    bb = im.getchannel("A").getbbox()
                    if bb:
                        im = im.crop(bb)
            im.thumbnail((360, 360))
            IMG_DIR.mkdir(parents=True, exist_ok=True)
            im.save(f, "WEBP", quality=70)
        except Exception:
            return None
    return "data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()


def _has_alpha(data_uri: str) -> bool:
    import base64, io
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(data_uri.split(",", 1)[1])))
    return im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 255

TEMPLATE = Path(__file__).with_name("site_template.html")


OFFICIAL_HOSTS = ("pokemon-card.com", "pokemoncenter-online.com", "onepiece-cardgame.com", "yugioh-card.com", "naruto-cardgame.com",
                  "topps.com", "p-bandai.jp", "carddass.com", "union-arena.com", "unionarena-tcg.com")


def _confidence(d: dict) -> str:
    """確度のラベル。official=公式サイト（ブランド公式・公式ストア）、shop=販売店の自分のページ、predicted=日程表などからの予想"""
    if "日程表画像" in (d.get("found_via") or "") or "予想" in (d.get("note") or ""):
        return "predicted"
    host = urlparse(d.get("source_url") or "").netloc.lower()
    if any(host == h or host.endswith("." + h) for h in OFFICIAL_HOSTS):
        return "official"
    return "shop"


def _diff(con, since: str | None, listings: list, leads: list) -> dict:
    """前回公開（meta.last_published_at）からの新着・変更・終了。前回がなければ空。"""
    out = {"since": since, "new": [], "changed": [], "ended": []}
    if not since:
        return out
    brief = lambda x: {"card_type": x["card_type"], "shop": x.get("shop"), "product": x.get("product_name") or x.get("product") or x.get("summary", "")[:60]}
    byid = {x["id"]: x for x in listings}
    for x in listings:
        if x["first_seen_at"] > since and x["status"] != "closed":
            out["new"].append({**brief(x), "id": x["id"]})
    for r in con.execute("SELECT listing_id, change, detail, at FROM changes WHERE at > ? AND change IN ('changed','closed') ORDER BY id", (since,)).fetchall():
        x = byid.get(r["listing_id"])
        if not x: continue
        if r["change"] == "closed":
            out["ended"].append({**brief(x), "id": x["id"]})
        elif x["first_seen_at"] <= since:
            out["changed"].append({**brief(x), "id": x["id"], "detail": r["detail"]})
    for u in leads:
        if u["reported_at"] > since:
            out["new"].append({**brief(u), "id": "un-%s" % u["id"]})
        elif u.get("end_at") and since < u["end_at"] < db.iso(db.now()):
            out["ended"].append({**brief(u), "id": "un-%s" % u["id"]})
    return out


def collect_data() -> dict:
    con = db.connect()
    stores_doc = json.loads(db.STORES.read_text(encoding="utf-8"))
    stores = {s["id"]: s for s in stores_doc["stores"]}
    listings = []
    for r in con.execute("SELECT * FROM listings ORDER BY COALESCE(end_at, '9999') ASC").fetchall():
        d = dict(r)
        d.pop("found_via", None)  # 内部用。公開ページには出さない
        ids = json.loads(d["pickup_store_ids"]) if d.get("pickup_store_ids") else []
        d["pickup_store_ids"] = ids
        d["cities"] = sorted({stores[i]["city"] for i in ids if i in stores})
        d["history"] = [dict(h) for h in con.execute(
            "SELECT change, detail, at FROM changes WHERE listing_id=? ORDER BY id", (r["id"],)).fetchall()]
        listings.append(d)
    now = db.now()
    unverified = []
    for r in con.execute("SELECT id, card_type, summary, shop, hint_url, apply_url, reason, reported_at, product, sale_type, start_at, end_at, result_at, result_text, buy_period, pickup, pickup_place, price, conditions, confidence FROM unverified WHERE resolved=0 ORDER BY id DESC").fetchall():
        d = dict(r)
        rep = db.parse_dt(d["reported_at"])
        if not d["end_at"] and rep and now - rep > timedelta(days=21):
            continue                      # 締切が分からないまま3週間たった情報は、古いので出さない
        d["confidence"] = d["confidence"] or "aggregator"
        unverified.append(d)
    today = db.now().date().isoformat()
    products = [dict(r) for r in con.execute(
        "SELECT card_type, product_name, product_code, list_price, price_unit, release_date, official_url, note, image_url FROM products "
        "WHERE release_date IS NULL OR release_date >= ? OR release_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' "
        "ORDER BY release_date", (today,)).fetchall()]
    # 画像は商品ごとにまとめて1回だけ載せる（発売予定の行にも、抽選・販売の行にも名前で引く）。過去の商品の画像も、抽選の行に使うため残す
    product_images = []
    for r in con.execute("SELECT card_type, product_name, image_url FROM products WHERE image_url IS NOT NULL").fetchall():
        img = _thumb(r["image_url"])
        if img:
            product_images.append({"card_type": r["card_type"], "name": r["product_name"], "image": img, "alpha": _has_alpha(img)})
    for p in products:
        p.pop("image_url", None)
    runs = [dict(r) for r in con.execute("SELECT kind, card_type, started_at, stats FROM runs ORDER BY id DESC LIMIT 20").fetchall()]
    since = (con.execute("SELECT value FROM meta WHERE key='last_published_at'").fetchone() or [None])[0]
    diff = _diff(con, since, listings, unverified)
    return {
        "built_at": db.iso(db.now()),
        "card_names": db.CARD_NAMES,
        # 画面のカード種タブ（agents/collector.md の ACTIVE_CARDS と同じ並びにする）
        "active_cards": ["pokemon", "onepiece", "topps", "yugioh", "unionarena", "naruto"],
        "diff": diff,
        "listings": listings,
        "unverified": unverified,
        "products": products,
        "product_images": product_images,
        "stores": [
            {k: s[k] for k in ("id", "kind", "chain", "name", "city", "address", "official_page", "card_types", "note")}
            for s in stores_doc["stores"]
        ],
        "chains": stores_doc["chains"],
        "shops_online": (so := json.loads((db.ROOT / "shops_online.json").read_text(encoding="utf-8")))["shops"],
        "topps_links": so.get("topps_official_links", []),
        "topps_physical": so.get("topps_physical", []),
        "stores_updated_at": stores_doc["updated_at"],
        "runs": runs,
    }


def build(out: Path) -> Path:
    data = collect_data()
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
