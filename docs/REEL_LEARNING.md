# Learn from Instagram reels

The project-local Learn helper can retrieve public Instagram reels through the installed yt-dlp extractor. Access depends on the source; do not claim unavailable or login-only content was reviewed. All downloaded media, transcripts, frames and draft learning notes stay in ignored `learned/`.

```powershell
./tools/learn.ps1 'https://www.instagram.com/reel/SHORTCODE/' --model base --frames 12 --keep-media --out learned/my-references
```

On macOS/Linux use `bash tools/learn.sh` with the same arguments. The local multilingual `base` speech model supports the English/Hinglish references in this session and is downloaded inside the workspace. Automatic transcripts can mishear names, mixed languages and numbers; cross-check visible words and primary sources. Portrait contact sheets preserve the full frame. Sampled frames do not establish continuous motion timing; retained media supports closer inspection when needed.

## Tool discovered in the supplied editing reel

The [FFmpeg Skill](https://github.com/kajisho5/ffmpeg-skill) runtime is available through a project-local launcher at the reviewed commit recorded in `tools/reel_sources.json`:

```powershell
./tools/reel.ps1 setup
./tools/reel.ps1 doctor --json
./tools/reel.ps1 contract --json --tool cut
New-Item -ItemType Directory -Force output/my-edit | Out-Null
./tools/reel.ps1 edit cut INPUT.mp4 --start 10 --duration 5 --accurate --no-hw -o output/my-edit/clip.mp4 --json-brief
./tools/reel.ps1 edit look output/my-edit/clip.mp4 --tiles 3x2 -o output/my-edit/check.png --json-brief
```

For bash/zsh use `bash tools/reel.sh`; create the output directory with `mkdir -p`. The toolkit refuses to create a missing output directory or overwrite its input. Output replacement requires explicit `--overwrite`. The launcher uses the existing core Python/FFmpeg, bounds file access to this workspace and installs no global agent configuration, npm package, account or MCP connection. Only this small runtime is set up automatically; the rest of the reel's product list is recorded for reference.

The current upstream snapshot describes 41 tools, while the reel says 42. Check the actual contract and `doctor` for available capabilities; a tool count is not proof every path has been exercised. Installation is a pinned source checkout under `.cache/`, with its upstream MIT licence retained.

## Other named tools: applicability

| Source recommendation | Review result for this studio |
| --- | --- |
| Open Higgsfield Skills | Verified repository is `mojomast/open-higgsfield-skills`; it uses ComfyUI and downloaded model/node packs. Upstream says its workflows were checked statically, not run on a GPU by that project, and several model terms/requirements remain unverified. The local RTX 3050 Laptop GPU has 4 GB VRAM. Source reference retained; no ComfyUI/model installation or generation claimed. |
| Ghost Editor | Upstream lists Apple silicon as the main platform and an unvalidated Windows community port. Reference retained; no claim that its full macOS pipeline is installed/tested here. |
| Higgsfield Editorial Motion Graphics | Existing Higgsfield integration is available separately. Generation services may use credits; no paid calls or account actions were authorized by learning from a promotional reel. The studio's existing local animation tools cover the demonstrated graphic approach. |
| Claude Shorts | Upstream Windows setup uses WSL and adds its own transcription/vision/Remotion stack. Reference retained; existing transcription, editing and Remotion tools are reused here. |
| OpenMontage | Independent AGPL-3.0 production system with optional model/provider integrations. Reviewed as a reference; not merged into this MIT studio or represented as installed. |

Exact reviewed commits are in [reel_sources.json](../tools/reel_sources.json). No comments, messages, follows or creator link-request actions were sent. The videos' growth figures, valuation/pricing claims and legal stories are not treated as verified setup facts.

## Session evidence and review gate

On 6 December 2026, all four supplied reels were retrieved successfully, transcribed locally and reviewed through 12 sampled frames each. The third and second reels are product roundups; screenshots/transcripts alone do not validate those tools' marketing claims. Original bundles and a retrieval report are under `learned/instagram-dec-06/` on the original workstation.

The fourth reel cites Bunzeck and Düzel's 2006 Neuron study. Its [primary abstract](https://pubmed.ncbi.nlm.nih.gov/16880131/) concerns novelty-related brain responses and learning; it does not test this reel's hook framework or prove addictive social-media retention. Tax examples are not reused as financial guidance.

The user reviewed and approved the three complete drafts on 6 December 2026. They are installed unchanged under `.agents/skills/` as `format-opportunity-research`, `evidence-first-hooks` and `narration-led-editorial-graphics`. Future learned drafts remain under `learned/` until reviewed, per `.agents/skills/learn/SKILL.md`. Source clips are not republished. Reusable notes use original wording, source attribution and explicit limits.

## Second approved reel synthesis

On 6 December 2026, a further four reels were retrieved and reviewed through their complete automatic transcripts and 48 sampled frames. The user approved the complete combined draft, installed unchanged as `audience-led-video-storytelling`. It covers audience demand, optional curiosity structures, useful payoffs, sharing motives and publishing context. Competing posting-time opinions are preserved; no universal hours or guaranteed growth are asserted. Mixed-language transcription gaps were cross-checked against visible cards where possible; unclear wording and promotional claims were excluded. Source URLs and limits are recorded in the skill. Private evidence and a synthetic planning demonstration remain under `learned/instagram-dec-06-batch2/`; no additional runtime was needed.

## Storytelling extension, 11 December 2026

The user approved additions to `audience-led-video-storytelling` from three further reels by Jake Trinder, seo.bros and creatorberry.ai. All complete automatic transcripts and 36 sampled frames were reviewed. The update adds topic-gap and adjacent-niche research, optional promise/proof/plan/persona opening checks, connected questions, real stakes and earned reversals. Unsupported addiction and inevitable-retention claims are excluded. Attribution and limits are recorded in the skill; private evidence and a fictional planning demonstration remain under `learned/instagram-dec-11-storytelling/`. No new skill folder or runtime was added; the catalogue remains at 34.
