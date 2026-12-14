#!/usr/bin/env python3
"""入荷Nowのまとめページの表から、指定した店（ファミマオンライン・ドラゴンスター・ゲオ・TSUTAYA）の
受付中／これから受付の抽選を拾い、「未確認」として登録できる形（inbox 用 JSON）で出す。
入荷Nowは自分で買うためだけに使う。文章は写さず、店名・商品・受付期間・当選発表・受取方法・応募条件の要点だけを自分の言葉で書く。
使い方:
  python3 scripts/scan_shops.py            # 拾った項目を JSON で標準出力へ
  python3 scripts/scan_shops.py --inbox    # inbox/<card>-<日時>-shops.json に書く（そのまま ingest できる）
"""
import datetime, html, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

UA = "tcg-miyazaki-collector (personal use)"
ROOT = Path(__file__).resolve().parent.parent
BASE = "https://nyuka-now.com/"
# まとめページ（ポケモン・ワンピース・遊戯王・ユニオンアリーナ）。商品別のページは検索で見つけて足す
HOME_PAGES = {2459: "pokemon", 97393: "onepiece", 72605: "yugioh", 134874: "unionarena"}
SEARCH_WORDS = ("ドラゴンスター", "ファミマオンライン", "ゲオ", "TSUTAYA")
BRANDS = [("ポケモン", "pokemon"), ("ONE PIECE", "onepiece"), ("ワンピース", "onepiece"), ("遊戯王", "yugioh"),
          ("UNION ARENA", "unionarena"), ("ユニオンアリーナ", "unionarena"), ("NARUTO", "naruto"), ("ナルト", "naruto")]
SHOP_RULES = [  # (見出しに含まれる語, 登録する店名)
    ("ファミマオンライン", "ファミマオンライン"), ("ドラゴンスター通販", "ドラゴンスター通販"), ("ドラゴンスター", "ドラゴンスター（店頭）"),
    ("ゲオ", "ゲオ"), ("GEO", "ゲオ"), ("TSUTAYA", "TSUTAYA"),
]
NOW = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
TODAY = NOW.date()


def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=25).read().decode("utf-8", "ignore")


def txt(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def brand_of(s):
    for k, v in BRANDS:
        if k in s: return v
    return None


def iso_dt(s, dflt="00:00", ref=None):
    """'12月13日(日)22:00' → ISO。年が書かれていないときは、そのブロックの「更新」日（なければ今日）より後で最も近い年にする。読めなければ None"""
    m = re.search(r"(?:(\d{4})年)?\s*(\d{1,2})月\s*(\d{1,2})日(?:\([^)]*\))?\s*(?:(\d{1,2}):(\d{2}))?", s or "")
    if not m: return None
    ref = ref or TODAY
    mo, d = int(m.group(2)), int(m.group(3))
    y = int(m.group(1)) if m.group(1) else ref.year
    if not m.group(1):
        try:
            if datetime.date(y, mo, d) < ref - datetime.timedelta(days=30): y += 1
        except ValueError:
            return None
    hh, mm = (int(m.group(4)), int(m.group(5))) if m.group(4) else map(int, dflt.split(":"))
    try:
        return datetime.datetime(y, mo, d, hh, mm, tzinfo=datetime.timezone(datetime.timedelta(hours=9))).isoformat()
    except ValueError:
        return None


def parse_page(page_url, body):
    out = []
    for seg in body.split("<h3")[1:]:
        head = txt(seg.split("</h3>")[0])
        shop = next((v for k, v in SHOP_RULES if k in head), None)
        head = re.sub(r"^[^>]*>", "", head).strip()
        if not shop or "詳細ページ" in head: continue
        if re.search(r"終了\s*$", head): continue                       # 見出しに「終了」の印があるものは入れない
        t = re.search(r"<table.*?</table>", seg, re.S)
        if not t: continue
        um = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日[^<]{0,8}更新", seg[:seg.find("<table")] + seg[seg.find("</table>"):seg.find("</table>") + 400])
        ref = datetime.date(int(um.group(1)), int(um.group(2)), int(um.group(3))) if um else None
        rows = {}
        for th, td in re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", t.group(0), re.S):
            rows[txt(th)] = td
        links = {txt(th): re.findall(r'href="([^"]+)"', td) for th, td in re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", t.group(0), re.S)}
        prods = [txt(x) for x in re.split(r"</p>|<br ?/?>", rows.get("対象商品", "")) if txt(x)]
        if not prods: continue
        end_s, start_s, res_s = txt(rows.get("終了日", "")), txt(rows.get("開始日", "")), txt(rows.get("当選発表", ""))
        cond_raw = txt(rows.get("応募条件", ""))
        form = txt(rows.get("抽選形式", ""))
        out.append(dict(shop=shop, head=head, prods=prods, start=iso_dt(start_s, "00:00", ref), end=iso_dt(end_s, "23:59", ref), end_s=end_s, res=iso_dt(res_s, "00:00", ref),
                        res_s=res_s, cond=cond_raw, form=form, apply=(links.get("応募ページ") or [None])[0], detail=(links.get("詳細ページ") or [None])[0], page=page_url))
    return out


def brief(c, form):
    """応募条件を、要点だけ自分の言葉で。"""
    k = []
    for pat, label in ((r"メルマガ会員", "メルマガ会員限定"), (r"モバイル会員", "モバイル会員限定"), (r"Ponta", "Pontaカード・アプリの連携が必要"),
                       (r"GEO ?ID|ゲオアプリ", "ゲオアプリ／GEO IDが必要"), (r"V ?会員|Vポイント|CLOUD PASS", "会員登録が必要"), (r"メンバーサービス", "メンバーサービスの抽選申込みページから応募"),
                       (r"顔写真付き|本人確認", "受取時に本人確認書類が必要"), (r"(お一人様|おひとり様|お1人様|1人)\s*\d*\s*(BOX|個|点)まで", "1人あたりの購入数に上限あり"),
                       (r"購入履歴", "購入履歴が必要"), (r"LINE", "LINE友だち登録が必要"), (r"アプリ", "アプリから応募")):
        if re.search(pat, c) and label not in k: k.append(label)
    return "、".join(k) or None


def pickup_of(shop, form, cond, prods_text, head):
    s = form + " " + cond
    if re.search(r"SHIBUYA|渋谷|北千住|新宿|大須", head + " " + s): return "outside", "県外の店（" + ("渋谷" if re.search(r"SHIBUYA|渋谷", head + s) else "県外") + "）で受取と見られる"
    if re.search(r"オンライン販売|配送|郵送|宅配", s) and not re.search(r"店舗受取|店頭", s): return "online", "配送・オンライン"
    if re.search(r"ファミリーマート", s): return "store_unknown", "ファミリーマート店舗（県内の店を選べるかは未確認）"
    if re.search(r"店頭", s) or shop in ("ゲオ", "ドラゴンスター（店頭）"): return "store_unknown", "店頭（受取店は応募先の店・県内可否は未確認）"
    return "online", "配送・オンライン（記載から推定）" if shop.endswith("通販") else "未確認"


def main():
    pages = dict(HOME_PAGES)
    for w in SEARCH_WORDS:
        try:
            for m in re.finditer(r'href="https://nyuka-now\.com/archives/(\d+)"[^>]*>([^<]{4,120})<', get(BASE + "?s=" + urllib.parse.quote(w))):
                b = brand_of(m.group(2))
                if b and "まとめ" in m.group(2) and int(m.group(1)) not in pages: pages[int(m.group(1))] = b
        except Exception as e:
            print("search fail", w, e, file=sys.stderr)
        time.sleep(2)
    items, seen = [], set()
    for pid, brand in list(pages.items())[:16]:
        url = f"{BASE}archives/{pid}"
        try: body = get(url)
        except Exception as e:
            print("skip", pid, e, file=sys.stderr); continue
        for r in parse_page(url, body):
            end = r["end"]
            if end and datetime.datetime.fromisoformat(end) < NOW: continue
            if not end and not r["res"]: continue
            card = brand_of(" ".join(r["prods"])) or brand
            prod = "・".join(p.replace("ポケモンカード ", "").replace("ONE PIECEカードゲーム ", "").strip() for p in r["prods"][:6])
            full = " / ".join(r["prods"])
            key = (r["shop"], full, end)
            if key in seen: continue
            seen.add(key)
            pk, place = pickup_of(r["shop"], r["form"], r["cond"], full, r["head"])
            buy = re.search(r"(?:購入|受取|販売)期間[：:]\s*(.+?)(?= / |（|※|$)", r["cond"])
            price = re.search(r"(?:税込|¥)\s*([\d,]{3,7})\s*円?|([\d,]{3,7})\s*円", r["cond"])
            summ = f"{r['shop']} {full}の{'WEB' if 'WEB' in r['form'] else ''}抽選（{r['end_s'] and '〜' + r['end_s']}）"
            items.append({
                "card_type": card, "shop": r["shop"], "product": full, "summary": summ,
                "sale_type": "lottery" if "抽選" in r["form"] else "first_come", "start_at": r["start"], "end_at": end, "result_at": r["res"],
                "result_text": None if r["res"] else (r["res_s"] or None), "buy_period": buy and buy.group(1).strip().rstrip("・ "),
                "pickup": pk, "pickup_place": place, "price": int((price.group(1) or price.group(2)).replace(",", "")) if price else None,
                "conditions": brief(r["cond"], r["form"]), "apply_url": r["apply"] or r["detail"], "hint_url": r["page"],
                "found_via": "入荷Now（各種の抽選・予約情報まとめ）", "confidence": "aggregator",
                "reason": "一次情報で未確認（入荷Nowの掲載のみ）。" + ("ファミマオンラインは海外からのアクセスを受け付けず、このサーバーからは開けない" if r["shop"] == "ファミマオンライン" else "応募ページは会員ログインなどが必要で、開かない"),
            })
        time.sleep(2)
    res = {"scanned_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "pages": list(pages)[:16], "items": items}
    if "--inbox" in sys.argv:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
        by = {}
        for i in items: by.setdefault(i["card_type"], []).append(i)
        for card, lst in by.items():
            f = ROOT / "inbox" / f"{card}-{stamp}-shops.json"
            f.write_text(json.dumps({"card_type": card, "run_at": res["scanned_at"], "products": [], "listings": [], "unverified": lst}, ensure_ascii=False, indent=1), encoding="utf-8")
            print("wrote", f, len(lst), file=sys.stderr)
    json.dump(res, sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
