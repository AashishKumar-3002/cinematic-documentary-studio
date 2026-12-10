# Studio production engine

Use this workflow for an end-to-end video. Begin with the user's intended outcome and format. Use the existing short, documentary, explainer, or repurpose guide for the selected production. Scope narrow assignments to the requested stage. Choose a lead skill and add specialists as the work requires.

Treat one to two videos per day as a capacity target. Keep quick productions and deeper investigations in the same queue with realistic effort estimates. Advance independent research while a script, cut, or release package awaits review.

## 1. Find the opportunity

Use format-opportunity-research to define the audience and comparison cohort. Inspect recent topics, leading channels, top-performing comparable uploads, and smaller channels whose videos outperform their usual work. Collect an ordinary sample alongside winners. Save public counts with URLs and snapshot dates. Keep short-form and long-form cohorts distinct and account for upload age, channel size, and the limits of public data.

Copy [the comparables header](../templates/video-comparables.csv) into an ignored research file. Run `python studio.py benchmark research/video-comparables.csv` for sample size, upload-age range, mean and median views, and median views per day. Same-day uploads are excluded from the per-day rate. State the sampling window and inclusion criteria alongside the result.

Use assess-format-demand to decide whether an underserved viewer question warrants a pilot, a hold or a pass.

Keep ranked pitches in `research/studio-slate.csv` using [the slate header](../templates/studio-slate.csv). For each pitch, record why now, what viewers already get, the gap, the evidence and visual feasibility. Use statuses such as candidate, researching, ready, or held. Link it to a project slug once selected. `python studio.py queue` shows the slate alongside active projects and their sign-offs.

## 2. Research and check what we can show

Build the claims and assets sheets before writing. Trace material claims to credible sources, record competing explanations and uncertainty, and collect rights-cleared material or plan original diagrams. Identify visual gaps early. Update the sheets as the script and edit evolve. Hold pitches whose essential claims or visuals cannot be supported.

## 3. Write, edit, and request script sign-off

Use audience-led-video-storytelling and, when needed, evidence-first-hooks. Draft the script, then run a separate editorial pass. Check the promise and payoff, factual support, spoken rhythm, transitions, pacing, and visuals needed to tell the story. Revise and bring the script, angle, and key sources to the user. Record the verdict for the submitted version. Iterate on feedback and wait for script approval before planning the edit or producing the video.

## 4. Direct the video second by second

Cover the entire running time in `direction.csv`. Rows can span several seconds when a shot holds. Record spoken text and voice direction, picture or B-roll, claim and asset references, framing, on-screen text, animation, transitions, sound, and why the beat earns its place. For specific cues, mark the spoken word and place the event on its actual frame after recording. Plan an original visual language for the story and check a representative sequence before full production.

## 5. Direct narration and review the actual cut

Mark energy, tonal turns, pauses, emphasis, and pronunciation. Audition a representative passage, record, align the actual speech, and update the direction sheet. Watch the exported video at normal speed. Step through frames around edits, animated reveals, caption changes, and narration cues. Check legibility at phone size, factual meaning, narration-to-picture alignment, and sound balance. Record notes with version and timecode. Bring the actual final cut to the user, iterate on feedback, and secure cut approval before completing release packaging.

## 6. Package and publish

Prepare title and thumbnail options, description, captions, sources and credits, relevant tags, and platform settings. Propose visibility and a publish time with timezone using first-party audience activity when available. The user approves a specific package and explicitly authorizes scheduling or publishing it. Use the appropriate platform tool and verify the resulting status. Record the actual video ID, release time and settings.

## 7. Learn and feed the next slate

When sufficient first-party data exists, review performance at useful intervals such as 24 hours and 7 days. Compare reach, click-through, and retention where available, including the opening and payoff. Record the observation apart from potential explanations. Feed a concrete candidate or experiment back into the slate. Capture each piece of user feedback, and use studio-self-improvement to carry lasting preferences and verified fixes forward.

## Record sign-offs

These commands store editorial decisions in `project.json`. Submit the files the user actually reviewed. For release, include the package and its approved supporting files such as the selected thumbnail and captions. Use a fresh version on each resubmission.

```text
python studio.py gate my-video script submit --version v1 --artifact script.md --artifact claims.csv --artifact editorial-review.md
python studio.py gate my-video script approve --version v1 --note "User approved script v1"
python studio.py gate my-video final-cut submit --version v1 --artifact out/cut-v1.mp4
python studio.py gate my-video final-cut revise --version v1 --note "User asked to shorten the opening"
```

The three gate names are `script`, `final-cut`, and `release`. Record `approve` or `revise` after the user's actual response. A changed submitted file, missing artifact, or new upstream submission makes dependent sign-offs stale. Check `studio.py status <slug>` before advancing. This ledger records decisions locally. Scheduling and analytics access require the relevant platform tools and authorization.
