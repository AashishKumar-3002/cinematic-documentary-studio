# Rushes interface specification

For film production and the setup test, use the original [documentary visual direction](docs/DOCUMENTARY_DESIGN.md).

## Direction study

|Direction|Composition and strength|Decision|
|---|---|---|
|Printed call sheet|Ivory paper, compact red headlines, wide ruled index. Fast reading for a producer.|Baseline comparison showed a wall of type for artists. Keep its alignment.|
|Screening room|Edge-to-edge still and floating controls, narrow horizontal shelf. Best uninterrupted image.|Too little space for settings, poor for audio notes and long scripts. Keep the media emphasis.|
|Editing bench · selected|Graphite rail, framed picture, nearby inspector, apricot selection and a small staggered frame mark. Different work surfaces share a single scale.|The central image can change shape while controls stay predictable. The mark and warm selection are recognisable without covering the art.|

## Rules for implementation

- Use the tokens in [style.css](hub/dashboard/style.css). Background #101113, rail #161719, surface #202225, raised #2b2d31, main text #f6f6f4, secondary #b5b7be, action #ffab75 with dark ink. Fine #36383e rules separate regions. Use higher contrast #74777f for input boundaries. Error #ffaaa3 needs an explanatory message.
- Serve Instrument Sans locally with system sans fallback. Use 32/36 semibold page headings, 22/28 section headings, 16/24 body, 14/20 controls, 13/18 metadata. Use tabular digits for playback. A short feature title may scale up to 48. No uppercase paragraphs. Allow zoom and wrapping.
- Work on a 4px scale. Use 8px between related controls, 16 within a group, 24 between panels, 32–48 at page edges. Navigation is roughly 200px, inspectors 280–340px, main area fluid up to 1500px. Corners 6px for controls and 10px for media. Use rules before boxes. Reserve shadow and dimming for modal focus.
- The left rail separates making, project work and reference. Always indicate the current location by weight and background. On narrow screens put the same links behind a labelled menu, with an accessible expanded state. Use a skip link and move focus on route change. Support browser history.
- Simple 24-unit outline SVGs use currentColor. Pair icons with text except familiar compact actions with accessible names. One filled action per active task. Secondary controls use a subtle surface, links use an explicit verb, selected options retain a visible edge or marker. Provide hover, keyboard focus, pressed, busy and disabled states.
- Label every field outside the value. Use native selectors, range and file controls with keyboard alternatives. Pair aspect and duration in an inspector. Keep advanced settings in disclosures. Preserve a brief while visiting the library. Escape closes native dialogs, focus returns to the opener. Use a panel for a bounded edit, a route for sustained work.
- Studio art illustrates possibilities. Label it as reference where confusion is possible. A preview uses the actual selected source with contain framing unless the user chooses crop. The frame strip may crop thumbnails. Give timing, playback and export status adjacent positions. Never autoplay sound.
- Loading names the operation. Empty states offer an appropriate first action. Failures retain input, report the cause and offer retry when possible. Confirm writes in context. Announce status without reading the whole page after each update. Use 120ms colour transitions only and respect reduced motion.
- At tablet widths collapse the rail and allow secondary panels to stack. On phones prioritize the source and next action. Horizontal overflow belongs only inside explicit frame strips. Check 320, 375, 390, 540, 768, 1024, 1280 and 1600. Aim for 44px touch targets, 4.5:1 text and 3:1 functional edges. Test keyboard traversal, actual media, empty and failure paths.
- Reject decorative icon boxes, glows, purple-blue gradients, artificial stats, repeated marketing cards, glass panels, sales copy, fake model controls, stock avatars and unlabeled status dots. Avoid nested cards. Require a reason for each motion and each alternate layout.

## Reference review

The supplied [design map](https://www.instagram.com/p/DgzvNDeG7qa/) guided the sequence of work. Its tooling and adoption numbers are suggestions. Checked upstream instructions as references only, without installing packages or copying brand assets.

|Source|Upstream distribution checked|Decision|
|---|---|---|
|[Unslop](https://github.com/heydamir/unslop)|Claude plugin via heydamir/unslop marketplace|Capture the original first and identify repeated tells.|
|[Impeccable](https://github.com/pbakaus/impeccable)|npx impeccable install|Use separate critique and hardening passes.|
|[Hallmark](https://github.com/Nutlope/hallmark)|npx skills add nutlope/hallmark|Define the page job and check eight widths.|
|[awesome-design-md](https://github.com/VoltAgent/awesome-design-md)|Markdown reference collection|Borrow the specification structure only.|
|[UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)|uipro init with target agent|Use control and accessibility checks. Skip palette generation.|
|[frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design)|Anthropic example-skills plugin|Commit to one identity.|
|[theme-factory](https://github.com/anthropics/skills/tree/main/skills/theme-factory)|Same marketplace|Compare whole themes before committing.|
|[brand-guidelines](https://github.com/anthropics/skills/tree/main/skills/brand-guidelines)|Same marketplace|Keep the token discipline and avoid adopting another brand.|
|[diagram-design](https://github.com/cathrynlavery/diagram-design)|npx skills add cathrynlavery/diagram-design|Use direct labels on activity bars. A diagram dependency adds little here.|
