async page => {
  // Records the user-guide videos at exactly the page size (no grey border).
  // Run through record_videos.ps1, which replaces __MEDIA__ with the absolute docs/media/ path.
  const media = '__MEDIA__';
  const only = null;  // e.g. ['setup'] to re-record one video
  const videos = [['setup', 8], ['alert', 5], ['whatsapp', 6]].filter(v => !only || only.includes(v[0]));
  const seconds = 5, size = { width: 1280, height: 800 };
  await page.setViewportSize(size);
  for (const [name, slides] of videos) {
    await page.goto(`http://127.0.0.1:8765/tools/video_player.html?v=${name}&s=${seconds}`);
    await page.waitForLoadState('networkidle');
    await page.screencast.start({ path: media + name + '.raw.webm', size, fps: 25 });
    await page.waitForTimeout((slides * seconds + 1) * 1000);
    await page.screencast.stop();
  }
  return 'recorded ' + videos.map(v => v[0]).join(', ');
}
