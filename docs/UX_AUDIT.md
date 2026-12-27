# Rushes UX and accessibility review

Open the [before-and-after gallery](../.cache/overhaul/comparison.html) in the working checkout. Expand a screen to compare the original and revised interface. The local gallery includes project imagery and stays outside Git.

|Task|Original friction|Verified outcome|
|---|---|---|
|Start a project|The first screen opened on an existing cut. Choosing a format and writing a brief involved two dialogs.|Create opens a visual studio selector. A single brief collects source, direction and delivery. An isolated browser test created a project, checked the saved aspect and specialist, edited its task and copied the details into the handoff field.|
|Build a sequence|The first opportunity to inspect framing came during export.|Loaded three sample images, moved a frame, switched to portrait crop and exported a 720 × 1280 silent WebM. The same source frames remain available for another edit.|
|Review a cut|Project inspection redirected to the home screen. A portrait layout regression put the transport below the fold.|The dedicated review screen fits the full frame, transport and timed-note action together on desktop. Verified note persistence, seeking and version selection using registered media.|
|Reuse material|Skills, techniques and media looked like interchangeable search results.|A discipline index selects techniques. Applying a lens choice carries its description into the brief. Selecting a cut in Library opens its specific version in review.|
|Use a phone|Featured artwork overflowed narrow layouts during implementation.|Adjusted the media container, stacked inspectors and checked document width across all nine routes at 320, 375, 390, 540, 768, 1024, 1280, 1366 and 1600 pixels. Final run found no horizontal page overflow.|

## Verification and limits

- Captured all nine revised routes at 1366 and 390 pixels. Inspected compositions, active navigation, portrait framing, timeline visibility and the discipline index. The mobile sequence puts the media and frame order above the settings.
- Ran axe-core 4.10.3 in Chromium with WCAG 2 and 2.1 A/AA rule tags on the nine default route states at both capture widths. Zero automated violations. This covers the tested screens and states. Screen-reader usability, Safari and Firefox require separate testing.
- The underlying Python suite passed all 46 tests. Project creation and review writes used a temporary workspace. Sequence recording requires a compatible foreground browser tab. Brief drafts, imported sequence images and the latest sequence export are held in tab memory.
- A large catalog can still require search or filtering. Project activity describes recorded production work. Render performance on large source image sets and long-running recordings was outside the tested sample.
