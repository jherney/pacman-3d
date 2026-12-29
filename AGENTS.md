# AGENTS.md

## Layout
- `index.html` is the entire web game: HTML, CSS, and Three.js JS inline in one file. No build step, bundler, or framework. Three.js loads from a CDN import map pinned to `0.160.0`.
- `pacman_3d.py` is a separate stdlib-only terminal game sharing no code with the web version. It needs a real TTY (`python3 pacman_3d.py`) and has no automated tests.
- Vercel serves `index.html` from `main`. Pushing to `main` triggers a production deploy at https://pacman-3d-dusky.vercel.app.

## Web game
- Keep `window.__G`, `window.__build`, and `window.__camera` exported; Playwright tests use them.
- Tests set `window.__skipRender = true` to skip `renderer.render` (software WebGL is slow); keep the guard around both render calls so logic/DOM still update each frame.
- Tests serve `index.html` and `node_modules/three/build/three.module.js` via route interception, so they need no server or internet. Keep the CDN import-map version in sync with `package.json` / lockfile (`three@0.160.0`).
- Playwright launches Chromium with SwiftShader flags in `playwright.config.js` for headless WebGL. Do not remove them.
- Mobile behavior keys off `@media (pointer: coarse)` in CSS and `IS_TOUCH = matchMedia('(pointer: coarse)').matches` in JS. Touch controls are `#touch button[data-k]`, shown only while JS sets `body.playing`; copy uses `.kbd-only` / `.touch-only` variants.
- High score uses `localStorage['pacman3d_hi']` and is written as soon as the score beats `HI`. Do not change the key or delay saving.
- Tests enforce balance: ghosts top out at 4.4 (Pac-Man is 4.6) from level 7, and power pellets last `max(3, 7 - 0.5 * max(0, level - 6))` seconds. Update tests with intentional balance changes.
- Cells are `'#'` (wall) or `' '` (open) on a `GH x GW` grid; `DIRS` is N/E/S/W. `G.state` is one of `title`, `ready`, `play`, `paused`, `over`; `Mover` moves cell-to-cell with progress `t`.

## Commands
- One-time test setup: `npm install && npx playwright install chromium`
- All browser tests: `npm test` (headless Chromium, roughly 10 seconds)
- Focused test: `npx playwright test -g "touch buttons"`
- Local preview: `python3 -m http.server 8000` from this directory
- No lint, typecheck, or build scripts exist.
- Deploy status: `vercel ls --format json` from this directory. `.vercel/` and `.env.local` are local-only and ignored; never commit them.
