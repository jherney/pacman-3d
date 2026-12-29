const { test, expect } = require('@playwright/test');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const URL = 'http://pacman.test/';

// Serve the page and Three.js from disk, so the tests need no server or internet.
async function load(page) {
  await page.route('**/*', route => {
    const url = route.request().url();
    if (url === URL) return route.fulfill({ contentType: 'text/html', body: fs.readFileSync(path.join(root, 'index.html')) });
    if (url.endsWith('/three.module.js')) {
      return route.fulfill({ contentType: 'text/javascript', body: fs.readFileSync(path.join(root, 'node_modules/three/build/three.module.js')) });
    }
    return route.fulfill({ status: 404, body: '' });
  });
  await page.goto(URL);
  await page.waitForFunction(() => window.__G);
}
async function start(page) {
  await load(page);
  await page.keyboard.press('Enter');
  await expect.poll(() => state(page)).toBe('ready');
}
const state = page => page.evaluate(() => __G.state);

test('holding a turn key makes one turn', async ({ page }) => {
  await start(page);
  const { heading, want } = await page.evaluate(() => {
    const heading = __G.pac.d;
    for (let i = 0; i < 6; i++) dispatchEvent(new KeyboardEvent('keydown', { key: 'a', repeat: i > 0 }));
    return { heading, want: __G.want };
  });
  expect(want).toBe((heading + 3) % 4);
});

test('separate presses each turn', async ({ page }) => {
  await start(page);
  const { heading, want } = await page.evaluate(() => {
    const heading = __G.pac.d;
    for (let i = 0; i < 2; i++) dispatchEvent(new KeyboardEvent('keydown', { key: 'a' }));
    return { heading, want: __G.want };
  });
  expect(want).toBe((heading + 2) % 4);
});

test('ghosts speed up each level but stay slower than Pac-Man', async ({ page }) => {
  await start(page);
  const speeds = [];
  for (const level of [1, 4, 7, 8, 12, 30]) {
    await page.evaluate(level => {
      __G.level = level; __build();
      __G.ghosts.forEach(g => { g.delay = 0; g.speed = 0; });
      __G.state = 'play';
    }, level);
    await page.waitForFunction(() => __G.ghosts[0].speed > 0);
    const [ghost, pac] = await page.evaluate(() => [__G.ghosts[0].speed, __G.pac.speed]);
    expect(ghost, `level ${level}`).toBeLessThan(pac);
    speeds.push(ghost);
  }
  expect(speeds[0]).toBe(3);
  expect(speeds).toEqual([...speeds].sort((a, b) => a - b));
  expect(speeds[2]).toBeGreaterThan(speeds[1]);
});

test('power pellets last less time on later levels', async ({ page }) => {
  await start(page);
  const times = [];
  for (const level of [1, 6, 10, 14, 30]) {
    await page.evaluate(level => {
      __G.level = level; __build();
      const p = [...__G.pellets.values()].find(p => p.power);
      Object.assign(__G.pac, { cx: p.x, cy: p.y, moving: false, t: 0, speed: 0 });
      __G.state = 'play';
    }, level);
    await page.waitForFunction(() => __G.power > 0);
    times.push(await page.evaluate(() => { __G.state = 'paused'; return __G.power; }));
  }
  const expected = [7, 7, 5, 3, 3];
  times.forEach((t, i) => {
    expect(t).toBeLessThanOrEqual(expected[i]);
    expect(t).toBeGreaterThan(expected[i] - 0.9); // a few frames may have passed
  });
});

test('a new high score survives closing the tab mid-game', async ({ page }) => {
  await start(page);
  await page.evaluate(() => { __G.score = 5000; });
  await expect.poll(() => page.evaluate(() => localStorage.getItem('pacman3d_hi'))).toBe('5000');
  await page.reload();
  await page.waitForFunction(() => window.__G);
  await expect(page.locator('.hi')).toHaveText('HI 5000');
});

for (const [best, text] of [[100, 'NEW HIGH SCORE!'], [9000, 'Best 9000']]) {
  test(`game over with a previous best of ${best} says "${text}"`, async ({ page }) => {
    await page.addInitScript(best => localStorage.setItem('pacman3d_hi', best), best);
    await start(page);
    await page.evaluate(() => { __G.score = 5000; });
    await page.waitForTimeout(200); // let the score be saved before the game ends
    await page.evaluate(() => {
      __G.lives = 1; __G.state = 'play';
      Object.assign(__G.ghosts[0], { cx: __G.pac.cx, cy: __G.pac.cy, moving: false, t: 0, delay: 0 });
    });
    await expect.poll(() => state(page)).toBe('over');
    await expect(page.locator('#msg')).toContainText(text);
  });
}

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('the pause button pauses and a tap resumes', async ({ page }) => {
    await load(page);
    await expect(page.locator('#pause')).toBeHidden();
    await page.locator('#msg').tap();
    await page.locator('#pause').tap();
    expect(await state(page)).toBe('paused');
    await expect(page.locator('#msg')).toContainText('PAUSED');
    await expect(page.locator('#pause')).toBeHidden();
    await page.locator('#msg').tap();
    expect(['ready', 'play']).toContain(await state(page));
    await expect(page.locator('#msg')).toBeHidden();
  });
});

test('P still pauses and resumes', async ({ page }) => {
  await start(page);
  await page.keyboard.press('p');
  expect(await state(page)).toBe('paused');
  await page.keyboard.press('p');
  expect(['ready', 'play']).toContain(await state(page));
});

test('switching away pauses, and coming back does not resume by itself', async ({ page }) => {
  await start(page);
  await page.evaluate(() => { dispatchEvent(new Event('blur')); dispatchEvent(new Event('focus')); });
  expect(await state(page)).toBe('paused');
});

test('hiding the tab pauses', async ({ page }) => {
  await start(page);
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { value: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  expect(await state(page)).toBe('paused');
});

test('switching away on the title screen does nothing', async ({ page }) => {
  await load(page);
  await page.evaluate(() => dispatchEvent(new Event('blur')));
  expect(await state(page)).toBe('title');
  await expect(page.locator('#msg')).toContainText('PAC-MAN 3D');
});
