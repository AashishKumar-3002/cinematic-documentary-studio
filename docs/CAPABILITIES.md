# Capability map

Use `python studio.py list` for packs and `python studio.py plan documentary` for stage handoffs. [SKILLS.md](SKILLS.md) lists each source and licence; this page explains when to use it.

| Need | First choice | Optional support | Runtime guide |
| --- | --- | --- | --- |
| Adapt a chapter, direct a drama, plan a campaign or compare creative treatments | video-director | Studio-specific skills in [recipes](../hub/director/studios.json) | [Director guide](DIRECTOR.md) |
| Choose a story and understand demand | audience-led-video-storytelling, format-opportunity-research | assess-format-demand, Last30Days, Scrapling | [Research](SKILLS.md) |
| Watch public topic feeds in the background | topic_monitor.py and native scheduler setup | assess-format-demand for editorial review | [Monitoring](MONITORING.md) |
| Learn from a video or repository | Learn | Local transcription and sampled frames | [Reel learning](REEL_LEARNING.md) |
| Build narrative and opening | audience-led-video-storytelling, evidence-first-hooks | production playbook, question/payoff ledger | [Workflows](../workflows/README.md) |
| Narrate and animate a documentary | cinematic-film | saved production feedback and editorial graphics | [Core setup](SETUP.md) |
| HTML layouts, kinetic text or captures | HyperFrames | bang-motion, Remotion, video-shotcraft | [Motion tools](MOTION_TOOLS.md) |
| Diagram or whiteboard insert | native cinematic diagrams | handdrawn-explainer | [Motion tools](MOTION_TOOLS.md) |
| Atmospheric illustration / style selection | animation-style-library, atmospheric-scene-direction | Lemo styles | [Creative tools](CREATIVE_TOOLS.md) |
| Pixel effects, audio rhythm or physics | PixelFX, librosa, React Three Rapier | procedural Three.js / exploded-view | [Creative tools](CREATIVE_TOOLS.md) |
| Painted music video or alternate explainer engine | explicit user choice | Paint MV, Anything2explainer | [Separate terms and runtimes](OPTIONAL_ENGINES.md) |
| Cut / inspect existing media | FFmpeg launcher | capture and repurpose workflow | [Reel tools](REEL_LEARNING.md) |
| Package release or inspect actual response | youtube-management | accurate captions, metadata, dated metrics | [Publishing](PUBLISHING.md) |

## Routing examples

| Request | Lead and useful support | What to verify |
| --- | --- | --- |
| “Make the opening of this documentary more engaging.” | Lead with `evidence-first-hooks`. Use `audience-led-video-storytelling` if the audience promise or payoff needs work. If the cut changes, use `narration-led-editorial-graphics` to check affected cues. | Read the revised opening aloud. Check the claims against their sources and the promise against the actual payoff. Inspect the affected cut if rendered. |
| “Make a 25-second animated explanation of this mechanism.” | Lead with `cinematic-film`. Use `narration-led-editorial-graphics` for timed diagram reveals. Add a specialist renderer if the mechanism calls for a capability such as a spatial exploded view. | Check the mechanism, portrait readability, speech-to-visual timing, sound balance and exported duration. |
| “Extract a vertical short from this finished interview.” | Lead with the [repurpose workflow](../workflows/repurpose.md) and the [FFmpeg launcher](REEL_LEARNING.md) for edit and inspection. Use `audience-led-video-storytelling` if the clip needs a new opening or bridge. | Confirm source context and reuse rights. Check reframing, caption legibility, cut boundaries and the standalone payoff. |
| “Prepare this finished video for YouTube.” | Lead with `youtube-management`. Use storytelling guidance if the title or thumbnail promise needs revision. | Check media, captions, credits and metadata against the delivered video. Follow the user's authorization for account actions. |

Choose the smallest toolset that explains the idea. Skill instructions are not installed runtime dependencies. Optional engines retain their terms; a successful local test is not a commercial-use licence. No unified CLI renderer for every engine is claimed.
