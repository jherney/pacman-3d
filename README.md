# pacman-3d

Third-person, PlayStation-era Pac-Man in your terminal. A raycast 3D maze with a trailing camera, pellets, power pellets and four ghosts.

    python3 pacman_3d.py

Needs a real terminal (80x24 or bigger) and Python 3. No dependencies.

Controls: `A`/`D` or left/right arrows turn (queued until the next opening), `S` or down arrow U-turns, `Q` quits.

## Web version (Three.js)

Open `index.html` through any static server, e.g. `python3 -m http.server` then visit http://localhost:8000. Same game as the terminal version, with a third-person chase camera. Three.js loads from a CDN, so it needs internet.

Web version extras: minimap, distinct ghost personalities (Blinky chases, Pinky ambushes, Inky flanks, Clyde loses nerve), danger arrows and red edge glow when a ghost closes in, bonus fruit, sound effects, persistent high score, warp tunnels from level 3 and lights-out fog from level 5.

Pause with `P` or the on-screen button; the game also pauses when you switch away. Ghosts speed up until level 7 but never outrun you, and after that power pellets wear off sooner. The high score is saved as soon as you beat it.

On phones and tablets, tap the on-screen `◀` / `▶` buttons to turn and `↺` to U-turn. The HUD, minimap, camera and controls adapt to portrait, landscape and safe areas.

## Tests

Browser tests for the web version (needs Node.js):

    npm install
    npx playwright install chromium
    npm test
