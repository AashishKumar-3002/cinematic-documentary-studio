# Phase 8 · Studio editor

From the repository root, use Node 22 LTS with npm, Python 3.12 and FFmpeg with ffprobe, libx264, AAC and lavfi on PATH. Use the existing studio Python environment.

```sh
npm --prefix editor ci --cache .cache/npm
npm --prefix editor run build
python3.12 studio.py dashboard
```

On Windows use `py -3.12` for Python. Open http://127.0.0.1:8765/ in a desktop browser with H.264/AAC playback. Build once and rebuild after editor updates. Restart the dashboard after a build. The bundle serves its own type, icons and scripts. Without a build the previous dashboard opens. Tools or /classic opens it directly.

## Make a cut

1. First launch creates The Last Light, a twelve-second storyboard with four original AI illustrations held for three seconds each and synthesized surf ambience. It does not invoke inference.
2. Click the film title to rename, start a film or open an editing copy of a completed Phase 7 episode. Episodes are discovered under output/<folder>/episode.json. The copy uses finished scene masters with their source audio, trim and incoming dissolves. Episode-wide music beds, captions and chapter metadata stay in the original project.
3. Drop MP4, MOV, WebM, JPG, PNG or WebP files into the window (up to 1 GiB each). Stills start as three-second holds. Edits use local 720p 24 fps stereo copies. Keep originals for full-resolution delivery.
4. Drag scenes in the left strip, storyboard or timeline to reorder. Drag the amber handles to trim the selected clip, or enter source frames in the inspector. Out is exclusive. An incoming dissolve overlaps both clips and their audio. Avoid overlapping both ends of a short clip.
5. Click the ruler to seek, the waveform to change scene volume, or the monitor speaker to mute only your preview. Space plays or pauses, arrows step one frame and S splits. The timeline shows repeated opening thumbnails and measured audio peaks. Browser playback is approximate during seeks and cuts. Inspect the encoded MP4 for final timing.
6. Review adds notes at the playhead. Notes follow their clip through splits and moves. Resolve with the check mark. Use Cmd/Ctrl+Z and Shift+Cmd/Ctrl+Z for undo and redo.
7. Save explicitly with Save or Cmd/Ctrl+S. Concurrent stale saves are rejected. The most recently saved project opens at startup. Export renders the current cut without saving edits or publishing anything. Download MP4 after rendering.
8. New scene calls the local produce workflow from text. Generate take can use the selected trimmed opening frame as a visual reference. It replaces the selected scene after success. The checkbox is optional. This requires compatible installed models and production dependencies. It can take several minutes. Wait for completion with the tab open. No model installation or licence acceptance is requested by the editor.

Projects, media copies, references, jobs and exports live under ignored output/editor. Back up that directory together. Media remain available for undo and other projects. Keep this loopback service local and import trusted media. The current timeline has one linked picture and audio sequence. Export opens a decoder per clip, so use short edits on memory-constrained machines and the longform CLI for large episodes.

## Checks

Run `python -m unittest tools.tests.test_cut_room -v` from the repository root. The media test requires FFmpeg. To smoke-test the UI, mute a clip from its waveform, save, reload, verify the audio setting, restore volume, split, undo and export. A fresh sample is 288 frames. Setting six-frame incoming dissolves on scenes two through four gives 270 frames.
