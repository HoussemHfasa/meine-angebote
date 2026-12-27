// Run on https://www.lidl.de/prm/promotions-list (signed in). One line per in-store coupon.
[...document.querySelectorAll('img[src*="static-coupons"]')].map(img => {
  let card = img;
  for (let i = 0; i < 6 && card.parentElement && !/gültig|Endet|heute/.test(card.innerText || ""); i++) card = card.parentElement;
  return {img: img.src, lines: card.innerText.split("\n").map(s => s.trim()).filter(Boolean)};
}).filter(c => c.lines.includes("Filiale"))
  .map(c => [c.img, ...c.lines.slice(c.lines.indexOf("Coupon zur Verwendung bei Filiale") + 1)].join("|"))
  .join("\n")
