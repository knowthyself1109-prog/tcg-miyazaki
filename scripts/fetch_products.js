// 公式サイトから「発売予定・最近の発売」を集めて候補を JSON で標準出力に出す。
// 使い方: node scripts/fetch_products.js   （収集担当が結果を見て inbox の products に入れる）
// 対象: ポケモンカード公式（JS描画なので Playwright で表示してから読む）、ONE PIECEカードゲーム公式（HTMLに日付が出る）
// 遊戯王公式は商品一覧の読み込み元 img.yugioh-card.com がこの環境で開けないため、ここでは取れない。遊戯王は scripts/fetch_yugioh.py（公式トップと商品ページ）で取る。
const UA = "tcg-miyazaki-collector (personal use)";
const today = new Date(); const cutoff = new Date(today.getTime() - 14 * 864e5);
const ymd = (y, m, d) => `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
const keep = (iso) => new Date(iso + "T00:00:00+09:00") >= cutoff;

async function onepiece() {
  const html = await (await fetch("https://www.onepiece-cardgame.com/products/", {headers: {"User-Agent": UA}})).text();
  const L = html.replace(/<(script|style)[^>]*>[\s\S]*?<\/\1>/g, " ").replace(/<[^>]+>/g, "\n").split("\n").map((s) => s.trim()).filter(Boolean);
  const out = [];
  const img = {};   // 商品名 → 画像URL（一覧のサムネイル。「noimage」の仮画像は使わない）
  for (const m of html.matchAll(/data-src="([^"?]+)[^"]*"[\s\S]{0,900}?linkListColTitle">([^<]+)</g)) if (!/noimage/.test(m[1])) img[m[2].trim()] = new URL(m[1], "https://www.onepiece-cardgame.com").href;
  L.forEach((l, i) => {
    const m = l === "発売日" && /^(\d{4})\.(\d{2})\.(\d{2})/.exec(L[i + 1] || "");
    if (!m) return;
    const d = ymd(m[1], +m[2], +m[3]); if (!keep(d)) return;
    if (/スリーブ/.test(L[i - 1])) return;   // 周辺商品（スリーブ）は対象外
    // 既存の登録名と同じ表記にそろえる（別商品として二重登録しない）
    const nm = L[i - 1].startsWith("ONE PIECE") ? L[i - 1] : "ONE PIECEカードゲーム " + L[i - 1];
    out.push({card_type: "onepiece", product_name: nm, product_code: (/【([A-Z]+-\d+)】/.exec(nm) || [])[1] || null, release_date: d, official_url: "https://www.onepiece-cardgame.com/products/", image_url: img[L[i - 1]] || null});
  });
  return out;
}
async function pokemon() {
  const {chromium} = require("playwright");
  const b = await chromium.launch({args: ["--no-sandbox"]});
  const ctx = await b.newContext({userAgent: UA});
  const out = [];
  for (const type of ["expansion", "construction", "others"]) {
    const pg = await ctx.newPage();
    try {
      await pg.goto(`https://www.pokemon-card.com/products/index.html?productType=${type}`, {waitUntil: "networkidle", timeout: 40000});
      await pg.waitForTimeout(1200);
      const imgs = await pg.evaluate(() => Object.fromEntries([...document.querySelectorAll(".product-card")].map((c) => [(c.querySelector(".product-title") || {}).innerText && c.querySelector(".product-title").innerText.trim(), (c.querySelector("img") || {}).src])));
      const L = (await pg.evaluate(() => document.body.innerText)).split("\n").map((s) => s.trim()).filter(Boolean);
      L.forEach((l, i) => {
        const m = l === "販売日" && /^(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日/.exec(L[i + 1] || "");
        if (!m) return;
        const d = ymd(m[1], +m[2], +m[3]); if (!keep(d)) return;
        const price = /^(\d[\d,]*)円/.exec(L[i + 3] || "");
        out.push({card_type: "pokemon", product_name: L[i - 2], release_date: d, list_price: price ? +price[1].replace(/,/g, "") : null, official_url: "https://www.pokemon-card.com/products/", image_url: imgs[L[i - 2]] || null});
      });
    } catch (e) { out.push({card_type: "pokemon", error: `${type}: ${e.message.slice(0, 80)}`}); }
    await pg.close();
  }
  await b.close();
  return out;
}
(async () => {
  const res = {fetched_at: today.toISOString(), items: [...(await onepiece()), ...(await pokemon())]};
  console.log(JSON.stringify(res, null, 1));
})();
