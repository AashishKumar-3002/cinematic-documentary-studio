# Rushes · local creative workspace

Product contract for the Studio dashboard. Run `python studio.py dashboard` and open [the local app](http://127.0.0.1:8765/). Rushes is the interface name. The CLI and repository keep their existing names.

## Who comes here and why

- A writer with a chapter needs a format, a question they can answer and a production brief they can hand off. They should never need to know a skill ID.
- A producer needs to compare treatments, choose collaborators and track the next real decision across several projects.
- An editor bringing stills needs to see the framing and order before exporting. A director returning with footage needs to record feedback on the right version at the right instant.
- A technical artist needs to find techniques, understand which specialist to use and check local prerequisites without running installers.

Make creation the front door. Preserve a short path straight to review. Keep each project resumable through its files, including from an agent without this UI. Priority order is truthful output, low-friction creation, continuity across reviews, then discovery of specialist capabilities.

## Navigation and interaction audit

|Baseline|Problem observed in source and snapshot|Destination and contract|
|---|---|---|
|Workspace #home|Recent cut occupies the first screen. Six unrelated tiles repeat part of Studios. No starting point for comparing directions.|Create #home previews selected treatments, starts a brief and resumes recent work.|
|Studios #studios|One list, many missing illustrations. Workflow codes compete with actual choices.|All studios, searchable by creative terms and filterable by workflow. Select a treatment to open its brief.|
|New project modal → second form|Repeated studio and ratio. Import disappears in second step. Choices are hidden in a datalist.|#brief combines title, prompt or text import, recipe question, length and canvas. Art direction, delivery and specialist choices expand on demand. The deliverable is a project folder.|
|Image sequence #sequence|Recorder starts before the first frame can be checked. No correction path.|Local timeline, images → preview → adjust framing, hold and order → record → inspect and download silent WebM. Session media lives in this tab.|
|Projects #projects|Index opens files, then redirects home for playback.|Search and filter production records. Inspect next task, files, gates and agent handoff. Open #review for playback.|
|Player inside Workspace|Buried behind unrelated discovery. Multiple versions need distinct feedback.|#review pairs selectable productions with a monitor, transport, version picker, timed notes, files and task. Portrait side frames seek to samples.|
|Library #craft|Techniques and rights entries presented alike. Ambiguous arrow actions.|Browse craft by discipline, apply an entry to the brief or inspect the owning project of a recorded asset.|
|Skills & tools #skills|Shared table implies tools can also be selected or launched.|Find a specialist by job or pack and add to the brief. Separate runtime inventory by detection state.|
|Usage #usage|Counts, queue and decisions have equal weight.|Activity surfaces waiting work, project counts by production type, feedback and recorded decisions. These are manifest counts.|
|Offline Director desk and shot review|Distinct CLI-generated HTML, no live persistence to dashboard.|Keep portable. Use `bible --html` for reference and `shots` for planning and review. Open available project review HTML from files.|

Primary path is Create → studio → brief → project files → copy instructions into the working agent → review versions and notes → revised instructions. The agent owns actual production, research, script and cut review, and release approvals. Alternate entry paths are Library or Skills → same brief, Projects → files or review, Activity → waiting project. Sequence operates independently of project creation. No account, inference API, cloud job history, automatic approval, upload or paid credit operation is exposed here.

## Persistence and integrations

- Loopback Python server in [dashboard.py](tools/dashboard.py), static allowlist and guarded JSON writes. GET /api/workspace joins project queue and legacy READMEs with [catalog](hub/catalog.json), [studios](hub/director/studios.json), [craft](hub/director/craft.tsv), [descriptions](hub/dashboard/skills.json) and local tool probes. A missing package file says nothing about a remote account.
- POST /api/projects takes slug, title, prompt, studio, format and settings. Director intake combines defaults with the user's angle, selected craft, delivery and skill names. The project creator writes a folder under projects. project.json holds workflow, director choices, stage, next_action, gates, outputs and feedback. Short/long, ratio and duration are independent.
- POST /api/task takes id, previous and action to reject stale writes. POST /api/note takes id, cut key, seconds and action. Notes join feedback by version. Both limit actions to 800 characters. The copied handoff includes next task and notes. A note does not change a sign-off.
- GET /projects/{id}/{file} serves allowed brief.md, script.md, direction.csv, README.md and build/review.html. GET /cuts/{id}/{key} supports byte ranges for registered MP4/WebM cuts and local proof material. Asset register entries expose IDs, creator, license and paths, without general filesystem serving.
- HTML canvas, captureStream and MediaRecorder handle sequence output. Browser codec support, available memory and foreground timing matter. Downloads must be saved before the tab closes.

## Companion surfaces and dependencies

|Audience and task|Input → output and boundary|
|---|---|
|Agent setup|[Setup](docs/SETUP.md) and [agent guide](docs/AGENTS_SETUP.md), platform launchers, install and doctor map skill packs to runtimes. list, plan and route explain workflow choices.|
|Director|direct or new scaffolds a project. bible and shots turn vocabulary and shot records into references and review material. [Direction guide](docs/DIRECTOR.md).|
|Producer|status, queue, benchmark and gate inspect manifests, compare similar uploads and record review decisions. [Workflow handoffs](workflows/README.md).|
|Researcher|[Topic monitoring](docs/MONITORING.md) scans configured sources on demand or via host scheduler. Last30Days and Scrapling support research. [Learn and reel tools](docs/REEL_LEARNING.md) handle source media, transcripts and sampled frames.|
|Artist and editor|[Motion](docs/MOTION_TOOLS.md), [creative helpers](docs/CREATIVE_TOOLS.md) and [optional engines](docs/OPTIONAL_ENGINES.md) consume treatments, media and scenes for animation, effects, voice, transcription, analysis, rendering and checks. Separate licensing and setup apply. Nyos builders, audition, verification and packaging scripts are production-specific.|
|Publisher|[Publishing](docs/PUBLISHING.md) connects media, metadata and credentials to authorized YouTube actions and performance inspection outside the browser.|

## Professional workflow research

Product documentation and supplied screens informed the interaction choices. No signed-in product testing is implied.

- [Higgsfield Cinema Studio](https://higgsfield.ai/blog/cinema-studio-guide) ties optics and movement to visual frames. Its supplied builder separates style from tempo. Keep a recognisable treatment visible while deciding, and distinguish artwork from output.
- [Runway](https://help.runwayml.com/hc/en-us/articles/37425232841875-Getting-Started-with-Generative-Video) offers different entrances and organizes results into sessions. Separate direct tools from agent briefs and keep versions with the project.
- [Krea](https://www.krea.ai/features/ai-video-generator) makes endpoints and output comparison tangible. Put the actual sequence on a strip and preserve the inputs after export.
- [Freepik Spaces](https://www.freepik.com/ai/docs/media-nodes) makes source media reusable. Bring skill and technique selections into the same working draft, with the choice visible.
- [Firefly](https://helpx.adobe.com/ca/firefly/web/firefly-video-editor/generate-videos/generate-video-using-firefly-models.html) connects generation to timeline frames and constrains incompatible options. Keep transport near the picture and lock settings during recording.
- [DaVinci Resolve manual](https://documents.blackmagicdesign.com/UserManuals/DaVinci_Resolve_20_Reference_Manual.pdf#page=58) separates media, focused viewer and inspector. Align controls to panel edges, reserve dense numerals for timing, and change the layout with the task. Use motion for playback and selection feedback.

## Catalog inventory

The following snapshot maps each brief to its question, workflow and supporting disciplines. Every skill consumes project context plus the material described by its task and returns agent work for the next stage. See [skill prerequisites](docs/SKILLS.md) for source and licensing. Tool detection is independent of agent selection.

|Studio|Decision|Workflow|Suggested skills|
|---|---|---|---|
|Cinema|Whose experience leads the scene?|fiction|atmospheric-scene-direction, threejs-scene|
|Anime & illustrated series|What should the world feel like?|fiction|animation-style-library, atmospheric-scene-direction, threejs-scene|
|Short drama|What keeps us watching?|fiction|atmospheric-scene-direction, cinetic-studio|
|Shorts & reels|What should viewers take away?|short|evidence-first-hooks, narration-led-editorial-graphics|
|Product ad|Which benefit can we show honestly?|campaign|motion-assets, exploded-view|
|Marketing & brand film|Who needs convincing?|campaign|audience-led-video-storytelling, hyperframes|
|Musical card & greeting|How should the message land?|campaign|paint-mv-storyboard, hyperframes|
|Editing room|What must survive the edit?|repurpose|cinetic-studio, video-shotcraft|
|Property tour|What matters about this space?|campaign|threejs-scene, atmospheric-scene-direction|
|Content factory & variants|What changes between versions?|repurpose|hyperframes, remotion-motion-graphics|
|Faceless storytelling|What carries the story without a host?|documentary|cinematic-film, narration-led-editorial-graphics|
|Documentary|What is the evidence trail?|documentary|cinematic-film, documentary-production-playbook|
|Explainer & tutorial|What should someone be able to do?|explainer|handdrawn-explainer, narration-led-editorial-graphics|
|Music visual & dance|What anchors the rhythm?|fiction|paint-mv-storyboard, atmospheric-scene-direction|
|Animation & stylized 3D|How should motion feel?|fiction|threejs-scene, animation-style-library|
|Custom production|What should the viewer experience?|custom|video-shotcraft, cinetic-studio|
|Training & screen recordings|What will the learner do?|custom|cursor-rig, hyperframes|
|Interviews & podcasts|What drives the conversation?|custom|cinetic-studio, video-shotcraft|
|Events & highlights|Which thread connects the footage?|custom|cinetic-studio, atmospheric-scene-direction|
|Motion design & titles|What should command attention?|custom|hyperframes, remotion-motion-graphics|
|Gameplay & commentary|What makes this moment worth following?|custom|video-shotcraft, narration-led-editorial-graphics|
|Loops & installations|Where will this play?|custom|threejs-scene, hyperframes|

|Workflow|Purpose|Stages|
|---|---|---|
|documentary|Research-to-release animated documentary; native cinematic-film primary|brief / research / story / visuals / narration / review / release / learn|
|explainer|Explain a mechanism through original diagrams and narration|brief / research / story / visuals / narration / review / release / learn|
|short|One clear promise and payoff in a standalone short|brief / research / story / visuals / narration / review / release / learn|
|repurpose|Adapt rights-cleared existing material into a self-contained video|brief / research / story / visuals / narration / review / release / learn|
|fiction|Direct a scripted film, short drama, anime or animated series|brief / development / screenplay / direction / review / release / learn|
|campaign|Produce a proof-led ad, greeting, tour or brand film|brief / development / screenplay / direction / review / release / learn|
|custom|Design a video from a free-form objective and selected skills|brief / development / screenplay / direction / review / release / learn|

|Skill|Job|
|---|---|
|alpha-cutout|Remove a solid background and export a transparent overlay for another scene.|
|animation-style-library|Choose a visual treatment, from painted miniatures to hand-drawn anime.|
|anything2explainer|Turn a source document into an illustrated explanation with the optional local toolkit.|
|atmospheric-scene-direction|Stage a reveal with light, weather, depth and a deliberate camera position.|
|audience-led-video-storytelling|Shape the opening, tension and payoff around what the viewer wants to know.|
|bang-motion|Animate a launch, title or product walkthrough with HTML and GSAP.|
|cinematic-film|Build a narrated film with timed shots, maps, images and captions.|
|cinetic-studio|Design motion graphics, tune editing rhythm and inspect the finished master.|
|content-studio|Choose a workflow and coordinate specialists from the initial brief through review.|
|cursor-rig|Choreograph cursor movement and clicks for a software walkthrough.|
|documentary-production-playbook|Plan a factual story with sources, voice direction and visual evidence.|
|evidence-first-hooks|Open with a concrete observation and build a question around it.|
|exploded-view|Separate parts of a 3D object to show how they fit together.|
|find-skills|Look for an additional specialist when a project needs a new capability.|
|assess-format-demand|Check whether an audience is responding to a topic or a repeatable format.|
|format-opportunity-research|Compare recent videos, identify breakout channels and find an underserved angle.|
|frame-capture|Capture frames from a browser composition for inspection or rendering.|
|handdrawn-explainer|Explain a process with sequential drawings and timed annotations.|
|hyperframes|Compose text, clips and animated HTML on a shared timeline.|
|hyperframes-cli|Preview, validate and render HyperFrames productions from the command line.|
|last30days|Investigate current discussions and recent interest in a topic.|
|learn|Extract production techniques from references and draft a reusable skill.|
|lemo-opuscar|Browse visual treatments and stage a sequence with the optional browser renderer.|
|make-the-film|Plan a short film from its premise through shot design and assembly.|
|motion-assets|Prepare reusable animated objects and graphic elements for a composition.|
|narration-led-editorial-graphics|Time highlights, callouts and diagrams to the words that explain them.|
|paint-mv|Coordinate a painted music video from visual concept to delivery.|
|paint-mv-animate|Plan motion for an approved illustrated sequence.|
|paint-mv-render|Assemble and export a painted sequence with its timing and sound.|
|paint-mv-storyboard|Translate musical phrases into an illustrated shot list and reference plan.|
|pixelfx|Build pixel effects, sprite sheets and transparent animation assets.|
|remotion-motion-graphics|Make reusable React compositions for editable titles, charts and variants.|
|scrapling-official|Collect structured public web material for a research brief.|
|scroll-film|Connect a visual sequence to scrolling in an interactive web story.|
|site-check|Check the layout and behavior of an interactive production.|
|studio-self-improvement|Turn review notes into a repeatable improvement for future productions.|
|threejs-scene|Block camera paths, build geometry and light a 3D scene in the browser.|
|video-shotcraft|Plan shot composition, transitions and movement for a sequence.|
|youtube-management|Prepare titles, descriptions, captions, publishing settings and performance reviews.|
|video-director|Turn a rough chapter into creative choices, shot instructions and continuity checks.|

|Local probe|Purpose|
|---|---|
|FFmpeg|Encode, trim and assemble video|
|FFprobe|Inspect streams and timing|
|Node.js|Run browser and motion tools|
|Lemo-Opuscar|Stage browser-rendered scenes|
|PixelFX|Produce pixel effects and sprites|
|Blender|Model, rig and render 3D scenes|
|HyperFrames|Animate HTML compositions|
|Remotion|Render React motion graphics|
|React Three Rapier|Simulate rigid bodies|
|Sculta|Build mesh assets|
|BoneDry|Rig and animate meshes|
|Paint MV|Plan and animate painted sequences|
|Anything2Explainer|Prepare illustrated explainers|
|yt-dlp|Retrieve public media and captions|
|Kokoro|Synthesize voiceover|
|Whisper|Transcribe recordings|
|Playwright|Capture browser scenes|
|OpenCV|Inspect frames and motion|
|librosa|Analyze beats and audio levels|

|Technique group|Choices|
|---|---|
|size|extreme-wide, wide, full, cowboy, medium, medium-close, close, extreme-close, insert, two-shot, group|
|angle|eye-level, low, high, overhead, floor, hip, shoulder, profile, three-quarter, frontal, rear, pov, dutch, reverse, under|
|lens|ultrawide, wide, environmental, normal, portrait, long, macro, anamorphic, fisheye, split-diopter, tilt-shift|
|focus|deep, shallow, rack, zone, follow, soft|
|move|locked, pan, tilt, whip-pan, whip-tilt, push, pull, truck-left, truck-right, pedestal-up, pedestal-down, crane-up, crane-down, jib-arc, arc, orbit, half-orbit, follow, lead, parallel, overtake, lag, counter, reframe, handheld, shoulder-follow, glide, creep, rush, reveal, wipe, through, flyover, flyby, top-track, dive, bank, roll, zoom-in, zoom-out, snap-zoom, dolly-zoom, snorri, vehicle, object-lock, probe|
|composition|thirds, symmetry, negative-space, layers, frame-in-frame, diagonal, triangle, vertical, silhouette|
|blocking|axis, eyeline, depth-swap, cross, threshold, distance, business, crowd|
|light|window, low-key, high-key, split, triangle, butterfly, rim, silhouette, practical, bounce, negative-fill, hard-sun, overcast, golden-hour, blue-hour, night, volumetric, neon, fire, tabletop|
|exposure|standard, crisp, smear, manual, bracket|
|scene|establish, cold-open, arrival, inciting, dialogue, interrogation, intimacy, confrontation, pursuit, fight, suspense, scare, investigation, exposition, montage, parallel, flashback, dream, training, reveal, reversal, decision, climax, aftermath, button, cliffhanger, interview, demonstration, tour, performance|
|genre|drama, mystery, horror, thriller, romance, comedy, adventure, fantasy, sci-fi, investigation, curiosity, portrait, demo, celebration, montage, tour|
|style|tv-cel, retro-cel, ink-action, realist-anime, romantic-cel, retro-sci-fi, mecha, hand-drawn, painted, watercolor, ink-wash, woodcut, graphic, comic, rotoscope, cut-paper, stop-motion, clay, pixel, toon-3d, realistic-3d, low-poly, miniature, naturalistic, noir, archival, product, diagram, mixed-media, source|
|color|slate, indigo, jewel, punch, warm-cool, neutral, pastel, mono, earth, match|
|tempo|measured, urgent, brisk, lyrical, slow-burn, source|
|acting|objective, reaction, subtext, voice, dialogue, contact|
|animation|ones, twos, threes, anticipation, breakdown, spacing, overlap, smear, lip-sync, parallax|
|edit|cut, match-action, graphic-match, j-cut, l-cut, jump, dissolve, cutaway, smash, fade|
|sound|room, foley, perspective, offscreen, silence, dialogue, score, motif|
|delivery|aspect, fps, language, captions, grade, mix, master, rights|
