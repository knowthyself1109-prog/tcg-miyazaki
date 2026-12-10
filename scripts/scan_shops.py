#!/usr/bin/env python3
"""入荷Nowのまとめページから、指定した店（ファミマオンライン・ドラゴンスター通販・ゲオ・TSUTAYA）の
受付中／これから受付の抽選を拾って JSON で標準出力に出す（収集担当が unverified に入れる材料）。
入荷Nowは自分で買うためだけに使う。文章は写さず、店名・商品・受付期間・当選発表だけを拾う。
使い方: python3 scripts/scan_shops.py
"""
import html, json, re, sys, time, datetime, urllib.request

UA = "tcg-miyazaki-collector (personal use)"
SEARCH = "https://nyuka-now.com/?s="
SHOPS = ["ファミマオンライン", "ドラゴンスター", "ゲオ", "TSUTAYA"]
HOME_PAGES = [2459, 97393, 72605]  # ポケモン / ONE PIECE / 遊戯王 のまとめ（自動で見つけた商品ページも足す）


def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=25).read().decode("utf-8", "ignore")


def lines(t):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    return [l.strip() for l in html.unescape(t).split("\n") if l.strip()]


def main():
    today = datetime.date.today()
    ids = list(HOME_PAGES)
    for q in ("ドラゴンスター", "ファミマオンライン"):
        try:
            for m in re.finditer(r'href="https://nyuka-now\.com/archives/(\d+)"[^>]*>([^<]*(?:ポケモンカード|ONE PIECE|遊戯王|NARUTO|ナルト)[^<]*)<', get(SEARCH + urllib.parse.quote(q))):
                if int(m.group(1)) not in ids: ids.append(int(m.group(1)))
        except Exception as e:
            print("search fail", q, e, file=sys.stderr)
        time.sleep(2)
    out, seen = [], set()
    for i in ids[:14]:
        try: L = lines(get(f"https://nyuka-now.com/archives/{i}"))
        except Exception as e:
            print("skip", i, e, file=sys.stderr); continue
        for k, l in enumerate(L):
            shop = next((s for s in SHOPS if l.startswith(s) and len(l) < 24 and "詳細ページ" not in l), None)   # 「〜の詳細ページ」は前の項目のリンクなので除く
            if not shop: continue
            blk = L[k:k + 16]
            j = " | ".join(blk)
            end = re.search(r"終了日 \| (\d+)月(\d+)日", j)
            prod = re.search(r"対象商品 \| (.+?) \| 抽選形式", j)  # 複数商品は " | " で並ぶ
            if not (end and prod): continue
            m, d = int(end.group(1)), int(end.group(2))
            y = today.year if m >= today.month - 6 else today.year + 1
            if datetime.date(y, m, d) < today: continue
            start = re.search(r"開始日 \| ([^|]+)", j); res = re.search(r"当選発表 \| ([^|]+)", j); cond = re.search(r"応募条件 \| ([^|]+)", j)
            key = (shop, prod.group(1), end.group(0))
            if key in seen: continue
            seen.add(key)
            out.append({"shop": shop, "product": prod.group(1).replace(" | ", " / "), "start": start and start.group(1).strip(), "end": f"{m}月{d}日" + (re.search(r"終了日 \| \d+月\d+日([^|]*)", j).group(1) or ""), "result": res and res.group(1).strip(), "cond_hint": cond and cond.group(1).strip()[:120], "page": f"https://nyuka-now.com/archives/{i}"})
        time.sleep(2)
    json.dump({"scanned_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "pages": ids[:14], "items": out}, sys.stdout, ensure_ascii=False, indent=1)


import urllib.parse
if __name__ == "__main__":
    main()
