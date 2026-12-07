// 遊戯王OCG公式の「商品情報」一覧（https://www.yugioh-card.com/japan/products/）を表示して読み、発売予定を JSON で標準出力に出す。
// 一覧は JS で描画され、読み込み元 img.yugioh-card.com は環境の許可ホストに入れてある。
// 使い方: node scripts/fetch_yugioh.js   （collector が items を card_type=yugioh の inbox の products に入れる）
// 対象外: デュエリストアイテム（プロテクター等の周辺商品）。ラッシュデュエルは公式の別サイトなので入らない。
const UA = "tcg-miyazaki-collector (personal use)";
const BASE = "https://www.yugioh-card.com/japan/products/";
(async () => {
  const {chromium} = require("playwright");
  const b = await chromium.launch({args: ["--no-sandbox"]});
  const pg = await (await b.newContext({userAgent: UA})).newPage();
  await pg.goto(BASE, {waitUntil: "networkidle", timeout: 45000});
  await pg.waitForTimeout(2500);
  const rows = await pg.evaluate(() => [...document.querySelectorAll("ul.products-lineup > li")].map((li) => ({
    code: li.getAttribute("name"), cat: (li.querySelector("dl dd") || {}).textContent, name: (li.querySelector("dt") || {}).textContent,
    date: (li.querySelector("dd.date") || {}).textContent, price: (li.querySelector("dd.price") || {}).textContent,
    img: (li.querySelector("figure img") || {}).src || "", href: ((li.querySelector("dd.detail a") || {}).getAttribute || (() => null)).call(li.querySelector("dd.detail a") || {}, "href"),
    limited: (li.querySelector("span.limited") || {}).textContent })));
  await b.close();
  const today = new Date(), cutoff = new Date(today.getTime() - 14 * 864e5);
  const items = [];
  for (const r of rows) {
    const name = (r.name || "").replace(/\s+/g, " ").trim(), cat = (r.cat || "").trim();
    if (!name || cat === "デュエリストアイテム" || /プロテクター|スリーブ/.test(name)) continue;
    const dm = /(\d{4})年\s*(\d{1,2})月\s*(?:(\d{1,2})日|(上旬|中旬|下旬))?/.exec(r.date || "");
    if (!dm) continue;
    let release = (r.date || "").replace(/\s+/g, "").replace(/\(.\)/, "");
    if (dm[3]) { release = `${dm[1]}-${String(dm[2]).padStart(2, "0")}-${String(dm[3]).padStart(2, "0")}`; if (new Date(release + "T00:00:00+09:00") < cutoff) continue; }
    else if (new Date(+dm[1], +dm[2] - 1, 28) < cutoff) continue;
    const pm = /(1パック|1ボックス)?\s*([\d,]+)円/.exec(r.price || "");
    const it = {card_type: "yugioh", product_name: name, release_date: release, official_url: BASE};
    if (pm) { it.list_price = +pm[2].replace(/,/g, ""); it.price_unit = pm[1] === "1パック" ? "pack" : pm[1] === "1ボックス" ? "box" : /デッキ/.test(cat) ? "deck" : /パック/.test(cat) ? "pack" : "set"; }
    if (r.href && !/^javascript/.test(r.href)) it.official_url = new URL(r.href, BASE).href;
    if (r.img && !/nowprinting/.test(r.img)) it.image_url = r.img;
    const lim = (r.limited || "").replace(/\s+/g, " ").trim();
    it.note = `公式商品一覧（${cat}）${lim ? "・" + lim : ""}`;
    items.push(it);
  }
  console.log(JSON.stringify({fetched_at: today.toISOString(), items}, null, 1));
})();
