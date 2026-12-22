// Optional offline browser exercise. Run through tests/dashboard_101.py.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");

async function exercise(browser, width) {
  const page = await browser.newPage({viewport:{width, height:840}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(15000);
  const q = css => page.locator(css);
  const select = id => q('input[data-episode="' + id + '"]');
  const start = Date.now();
  await page.goto("http://127.0.0.1:" + process.argv[2] + "/ui/?series=example#planner");
  await select("ex001").waitFor();
  const active = async n => assert.equal(await q(".planner-steps [aria-current]").getAttribute("aria-label"),
    n + ". " + ["Select Series", "Choose Lessons", "Themes & Preview", "Confirm", "Monitor"][n - 1]);
  const next = q(".planner-actions .btn-primary");
  const back = q(".planner-actions button").first();
  await active(2);
  assert(await next.isDisabled());
  assert(await next.evaluate(node => node.getBoundingClientRect().bottom <= innerHeight));
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert(await q(".planner-steps button").nth(2).isDisabled());
  await page.screenshot({path:"output/planner-after-" + width + ".png"});
  await q(".planner-context button").click();
  await active(1);
  await next.click();
  await select("ex001").check();
  await next.click();
  await active(3);
  await q("#planner-start select").selectOption({index:1});
  await back.click();
  assert(await select("ex001").isChecked());
  await next.click();
  assert.equal(await q("#planner-start select").evaluate(node => node.selectedIndex), 1);
  await q("#planner-start select").selectOption({index:0});
  await q(".planner-steps button").last().click();
  await active(5);
  await back.click();
  await active(3);
  await back.click();
  await q('.list-controls [name=size]').selectOption("100");
  await select("ex100").waitFor();
  assert.equal(await q(".planner-table tbody tr").count(), 100);
  assert.equal(await q(".lesson-images img").count(), 0);
  const elapsed = Date.now() - start;
  await page.getByRole("button", {name:"Next", exact:true}).click();
  await select("ex101").check();
  assert.equal(await q(".planner-table tbody tr").count(), 1);
  await q(".planner-details").click();
  const drawer = q(".lesson-drawer");
  await drawer.waitFor();
  const choices = drawer.locator(".video-themes");
  await choices.locator("input[value=forest_study]").waitFor({timeout:90000});
  for (const name of ["forest_study", "clear_sky", "lilac_notes", "exam_focus"]) {
    await choices.locator("input[value=" + name + "]").check();
    const frame = drawer.locator(".video-frames img");
    assert.match(await frame.getAttribute("src"), new RegExp("theme=" + name));
    await frame.evaluate(node => node.decode());
  }
  assert(await drawer.evaluate(node => node.scrollWidth <= node.clientWidth));
  await drawer.locator(".video-options").evaluate(node => { node.scrollTop = 0; });
  for (const img of await choices.locator("img").all()) await img.evaluate(node => node.decode());
  await page.screenshot({path:"output/drawer-" + width + ".png"});
  await page.keyboard.press("Escape");
  await drawer.waitFor({state:"hidden"});
  assert(await select("ex101").isChecked());
  await q(".lesson-details > summary").click();
  await q(".lesson-images > summary").click();
  await page.getByText("Preview placement", {exact:true}).click();
  for (const img of await q(".lesson-images img").all()) {
    await img.scrollIntoViewIfNeeded();
    await img.evaluate(node => node.decode());
  }
  assert.equal(await q(".lesson-images img:visible").count(), 2);
  const warning = page.getByText("चित्राची परवानगी तपासा", {exact:true}).first();
  await warning.waitFor();
  await warning.scrollIntoViewIfNeeded();
  const overflow = await page.evaluate(() => [...document.querySelectorAll(
    ".lesson-images img,.lesson-details .planner-reason,.lesson-images select,.planner-table td strong"
  )].filter(node => {
    const r = node.getBoundingClientRect();
    return r.width && (r.left < 0 || r.right > innerWidth + 1 || node.scrollWidth > node.clientWidth + 1);
  }).map(node => node.outerHTML.slice(0, 90)));
  assert.deepEqual(overflow, []);
  await q(".lesson-details").screenshot({path:"output/101-" + width + ".png"});
  await page.getByRole("button", {name:"Previous", exact:true}).click();
  await select("ex001").waitFor();
  assert(await select("ex001").isChecked());
  assert.match(await q(".list-selected p").textContent(), /ex001.*ex101/);
  assert.equal(await q(".planner-view .planner-sources-box").count(), 0);
  await next.click();
  await next.click();
  await active(4);
  const dialog = page.getByRole("dialog", {name:"Generating 2 lessons"});
  await dialog.waitFor();
  await dialog.locator(".video-themes img").first().waitFor({timeout: 90000});
  assert.equal(await dialog.locator(".video-frames img").count(), 2);
  for (const img of await dialog.locator("img").all()) await img.evaluate(node => node.decode());
  assert(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth));
  assert(await dialog.locator(".btn-primary").evaluate(node => node.getBoundingClientRect().bottom <= innerHeight));
  await dialog.screenshot({path:"output/confirmation-" + width + ".png"});
  await page.keyboard.press("Escape");
  await dialog.waitFor({state:"hidden"});
  await active(3);
  await back.click();
  assert(await select("ex001").isChecked());
  assert.deepEqual(errors, []);
  console.log(width, "px, 100 rows in", elapsed, "ms, page 2 crop and selection passed");
  await page.close();
}

(async () => {
  const browser = await chromium.launch({channel:"chrome", headless:true});
  try {
    for (const width of [360, 1440]) await exercise(browser, width);
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
