const { defineConfig } = require('@playwright/test');

module.exports = defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  use: {
    browserName: 'chromium',
    launchOptions: { args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] }, // WebGL without a GPU
  },
});
