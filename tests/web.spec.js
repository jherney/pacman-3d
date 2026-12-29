const { test, expect } = require('@playwright/test');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const URL = 'http://pacman.test/';

const pageHtml = fs.readFileSync(path.join(root, 'index.html'));
const threeJs = fs.readFileSync(path.join(root, 'node_modules/three/build/three.module.js'));

// Serve the page and Three.js from disk, so the tests need no server or internet.
async function load(page) {
  await page.addInitScript(() => { window.__skipRender = true; }); // skip WebGL draws; tests check logic and DOM
  await page.route('**/*', route => {
    const url = route.request().url();
    if (url === URL) return route.fulfill({ contentType: 'text/html', body: pageHtml });
    if (url.endsWith('/three.module.js')) return route.fulfill({ contentType: 'text/javascript', body: threeJs });
    return route.fulfill({ status: 404, body: '' });
  });
  await page.goto(URL);
  await page.waitForFunction(() => window.__G);
}
// Tap the center of an element directly; locator.tap() waits for stability on every frame,
// which is slow under software WebGL.
async function touchTap(page, selector) {
  const box = await page.locator(selector).boundingBox();
  await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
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
    await expect(page.locator('#touch')).toBeHidden();
    await touchTap(page, '#msg');
    await expect(page.locator('#touch')).toBeVisible();
    await touchTap(page, '#pause');
    expect(await state(page)).toBe('paused');
    await expect(page.locator('#msg')).toContainText('PAUSED');
    await expect(page.locator('#pause')).toBeHidden();
    await expect(page.locator('#touch')).toBeHidden();
    await touchTap(page, '#msg');
    expect(['ready', 'play']).toContain(await state(page));
    await expect(page.locator('#msg')).toBeHidden();
    await expect(page.locator('#touch')).toBeVisible();
  });

  test('shows touch instructions and hides keyboard help', async ({ page }) => {
    await load(page);
    const title = await page.locator('#msg').innerText();
    expect(title).toContain('Tap ◀ / ▶ to turn');
    expect(title).toContain('Tap ↺ to U-turn');
    expect(title).toContain('Tap to start');
    expect(title).not.toContain('arrow keys');
    expect(title).not.toContain('Click or press Enter');
    await expect(page.locator('#help')).toBeHidden();
  });

  test('touch buttons turn left, turn right and U-turn', async ({ page }) => {
    await load(page);
    await touchTap(page, '#msg');
    await page.evaluate(() => { __G.ready = 999; }); // keep the countdown from consuming queued turns
    const heading = await page.evaluate(() => __G.pac.d);
    const want = () => page.evaluate(() => __G.want);
    const clearWant = () => page.evaluate(() => { __G.want = null; });

    await touchTap(page, '#touch button[data-k="left"]');
    expect(await want()).toBe((heading + 3) % 4);
    await clearWant();
    await touchTap(page, '#touch button[data-k="right"]');
    expect(await want()).toBe((heading + 1) % 4);
    await clearWant();
    await touchTap(page, '#touch button[data-k="uturn"]');
    expect(await want()).toBe((heading + 2) % 4);
  });

  test('game over uses touch wording', async ({ page }) => {
    await start(page);
    await page.waitForFunction(() => __G.state === 'play');
    await page.evaluate(() => {
      __G.lives = 1;
      Object.assign(__G.ghosts[0], { cx: __G.pac.cx, cy: __G.pac.cy, moving: false, t: 0, delay: 0 });
    });
    await expect.poll(() => state(page)).toBe('over');
    await expect(page.locator('#msg')).toContainText('Tap to play again');
    await expect(page.locator('#touch')).toBeHidden();
  });

  test('fits a small phone and adapts when rotated to landscape', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 568 });
    await load(page);
    await touchTap(page, '#msg');
    await page.waitForFunction(() => __G.state === 'play');
    await expect(page.locator('#mini')).toBeVisible();

    const layoutFits = () => page.evaluate(() => {
      const fits = el => { const b = el.getBoundingClientRect(); return b.left >= -0.5 && b.right <= innerWidth + 0.5 && b.top >= -0.5 && b.bottom <= innerHeight + 0.5; };
      const hud = document.getElementById('hud');
      return {
        hud: fits(hud) && [...hud.children].every(fits),
        pause: fits(document.getElementById('pause')),
        mini: fits(document.getElementById('mini')),
        touch: [...document.querySelectorAll('#touch button')].every(fits),
        fov: __camera.fov, aspect: __camera.aspect,
      };
    });
    const portrait = await layoutFits();
    expect(portrait).toMatchObject({ hud: true, pause: true, mini: true, touch: true });
    expect(portrait.aspect).toBeCloseTo(320 / 568, 2);
    expect(portrait.fov).toBeGreaterThan(70); // wider FOV on narrow screens

    await page.setViewportSize({ width: 844, height: 390 });
    await expect.poll(() => page.evaluate(() => __camera.aspect)).toBeCloseTo(844 / 390, 2);
    const landscape = await layoutFits();
    expect(landscape).toMatchObject({ hud: true, pause: true, mini: true, touch: true });
    expect(landscape.fov).toBe(65);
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
