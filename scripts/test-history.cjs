const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const [phase, url, profile, chrome] = process.argv.slice(2);
(async () => {
  const ctx = await chromium.launchPersistentContext(profile, {
    executablePath: chrome, headless: true, viewport: {width: 1550, height: 880},
  });
  try {
    const page = ctx.pages()[0];
    page.on('pageerror', e => console.error('Browser exception:', e.message));
    page.on('console', m => { if (m.type() === 'error') console.error('Browser:', m.text().slice(0,350)); });
    await page.goto(url);
    if (phase === 'old') {
      // The old frontend stores the entire Zustand payload at this origin.
      await page.getByText('旧版笔记', {exact:true}).first().waitFor();
      await page.evaluate(() => {
        const task = {id: 'client-only', status: 'SUCCESS', markdown: '原浏览器独有的笔记正文',
          audioMeta: {title: '客户端旧笔记'}, formData: {}, createdAt: '2026-01-01T00:00:00Z',
          transcript: {full_text:'', segments:[]}};
        localStorage.setItem('task-storage', JSON.stringify({version:0, state:{tasks:[task], currentTaskId:task.id}}));
      });

    } else {
      if (!await page.locator('script[src*="/lazycat-index-"]').count()) {
        // 2.0.0 served its old HTML without a revalidation policy.
        // Its cached client must still be able to load server-side history.
        await page.getByText('服务器旧笔记',{exact:true}).first().waitFor();
        await page.reload();
      }
      assert.equal(await page.locator('script[src*="/lazycat-index-"]').count(), 1);
      for (const [title, body] of [['服务器旧笔记','旧版笔记'], ['客户端旧笔记','原浏览器独有的笔记正文']]) {
        await page.getByText(title,{exact:true}).first().click({timeout:20000});
        await page.getByText(body,{exact:true}).first().waitFor();
      }
      assert.ok(await page.evaluate(() => localStorage.getItem('task-storage').includes('client-only')));
      console.log('PASS: browser rendered both legacy history entries and their original Markdown');
    }
  } catch (e) {
    const p = ctx.pages()[0];
    console.error("Visible text:", (await p.locator("body").innerText()).slice(0,600));
    console.error("Databases:", await p.evaluate(() => indexedDB.databases()));
    throw e;
  } finally {
    await ctx.close();
  }
})().catch(error => {console.error(error);process.exitCode=1;});
