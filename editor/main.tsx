import React, { useState, useRef, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Clapperboard,
  PanelsTopLeft,
  SlidersHorizontal,
  Plus,
  Download,
  ChevronDown,
  Check,
  Film,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  Maximize,
  Scissors,
  Copy,
  Trash2,
  Undo2,
  Redo2,
  ZoomIn,
  ZoomOut,
  Volume2,
  VolumeX,
  AudioLines,
  X,
  FolderOpen,
  Upload,
  MessageSquare,
  ArrowUp,
  ArrowDown,
  LayoutGrid,
  GripVertical,
  GalleryHorizontalEnd,
  Scan,
  LoaderCircle,
  ChevronLeft,
  ChevronRight,
  MonitorPlay,
  Save,
  SquareSplitHorizontal,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
type Scene = {
  id: string;
  title: string;
  kind: string;
  media: string;
  wave: number[];
  start: number;
  end: number;
  frames: number;
  gain: number;
  fade: number;
  prompt: string;
  notes: { frame: number; text: string }[];
};
type Project = { id: string; title: string; version: number; scenes: Scene[] };
const fresh = (title = "Untitled film", scenes: Scene[] = []): Project => ({
  title,
  scenes,
  id: crypto.randomUUID().replaceAll("-", ""),
  version: 0,
});
const num = (n: number) => String(n).padStart(2, "0");
const tc = (f: number) =>
  [
    Math.floor(f / 86400),
    Math.floor(f / 1440) % 60,
    Math.floor(f / 24) % 60,
    f % 24,
  ]
    .map(num)
    .join(":");
const span = (s: Scene) => s.end - s.start;
const media = (s: Scene, ext = "mp4") => "/media/" + s.media + "." + ext;
const clamp = (x: number, max: number, min = 0) =>
  Math.max(min, Math.min(max, x));
async function api(op: string, body: unknown = {}) {
  const file = body instanceof File;
  const r = await fetch("/editor/" + op, {
    method: "POST",
    headers: file
      ? { "X-Extension": body.name.split(".").pop()! }
      : { "Content-Type": "application/json" },
    body: file ? body : JSON.stringify(body),
  });
  const v = await r.json();
  if (!r.ok) throw Error(v.error || r.statusText);
  return v;
}
function Icon({
  label,
  children,
  onClick,
  disabled = false,
}: {
  label: string;
  children: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      className="icon"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
    >
      {children}
    </button>
  );
}
function Player({
  s,
  frame,
  playing,
  mute,
  opacity,
  audioFactor = opacity,
}: {
  s: Scene;
  frame: number;
  playing: boolean;
  mute: boolean;
  opacity: number;
  audioFactor?: number;
}) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const v = ref.current!;
    const t = (s.start + frame) / 24;
    if (Math.abs(v.currentTime - t) > (playing ? 0.12 : 0.018))
      v.currentTime = t;
    v.volume = clamp((s.gain / 100) * audioFactor, 1);
    if (playing && v.paused) v.play().catch(() => {});
    if (!playing) v.pause();
  }, [frame, s, playing, opacity, audioFactor]);
  return (
    <video
      ref={ref}
      muted={mute}
      playsInline
      style={{ opacity }}
      src={media(s)}
      preload="auto"
    />
  );
}
function Wave({ s }: { s: Scene }) {
  const peaks = s.wave.slice(
    Math.floor((s.start / s.frames) * s.wave.length),
    Math.ceil((s.end / s.frames) * s.wave.length),
  );
  return (
    <svg viewBox={"0 0 " + peaks.length * 3 + " 40"} preserveAspectRatio="none">
      {peaks.map((a, i) => (
        <rect
          key={i}
          x={3 * i}
          y={20 - a * s.gain * 0.18}
          width="2"
          height={Math.max(0.6, a * s.gain * 0.36)}
        />
      ))}
    </svg>
  );
}
function App() {
  const [guided, setGuided] = useState(true);
  const [direction, setDirection] = useState(""),
    [studio, setStudio] = useState("cinema");
  const [p, set] = useState<Project>(fresh),
    [docs, setDocs] = useState<Project[]>([]),
    [episodes, setE] = useState<string[]>([]),
    [frame, F] = useState(0),
    [playing, play] = useState(false),
    [muted, mute] = useState(false),
    [mode, M] = useState("Edit"),
    [tab, T] = useState("Scene"),
    [zoom, Z] = useState(1),
    [busy, B] = useState("Opening workspace"),
    [error, E] = useState(""),
    [modal, D] = useState(""),
    [file, download] = useState(""),
    [dirty, mark] = useState(false),
    [note, N] = useState(""),
    [safe, S] = useState(false);
  const past = useRef<Project[]>([]),
    future = useRef<Project[]>([]),
    input = useRef<HTMLInputElement>(null),
    rail = useRef<HTMLDivElement>(null),
    screen = useRef<HTMLDivElement>(null),
    drag = useRef(-1);
  const scenes = p.scenes;
  let length = 0;
  const starts = scenes.map((s, i) => {
    length -= i ? s.fade : 0;
    const pos = length;
    length += span(s);
    return pos;
  });
  const f = clamp(frame, length - 1),
    i = Math.max(0, starts.filter((x) => x <= f).length - 1),
    s = scenes[i],
    at = f - starts[i],
    overlap = i > 0 && at < s.fade;
  function seek(n: number) {
    play(false);
    F(clamp(Math.round(n), length - 1));
  }
  function change(q: Project, record = true) {
    if (
      q.scenes.some(
        (x, j) => (j ? x.fade : 0) + (q.scenes[j + 1]?.fade || 0) >= span(x),
      )
    ) {
      E("Shorten the dissolves before trimming or moving this scene.");
      return;
    }
    if (record) {
      past.current = [...past.current.slice(-60), p];
      future.current = [];
    }
    play(false);
    set(q);
    mark(true);
  }
  function edit(o: Partial<Scene>) {
    change({
      ...p,
      scenes: scenes.map((x, j) => (i === j ? { ...x, ...o } : x)),
    });
  }
  function move(a: number, b: number) {
    if (a === b || a < 0 || b < 0 || b >= scenes.length) return;
    const arr = [...scenes];
    arr.splice(b, 0, ...arr.splice(a, 1));
    change({ ...p, scenes: arr });
    F(
      arr
        .slice(0, b)
        .reduce((n, x, j) => n + span(x) - (arr[j + 1]?.fade || 0), 0),
    );
  }
  function undo(back = true) {
    const [a, b] = back ? [past, future] : [future, past];
    const q = a.current.pop();
    if (q) {
      b.current.push(p);
      change({ ...q, version: p.version }, false);
    }
  }
  function split() {
    if (!s || at <= s.fade || span(s) - at <= (scenes[i + 1]?.fade || 0))
      return;
    const t = s.start + at;
    const arr = [...scenes];
    arr.splice(
      i,
      1,
      { ...s, end: t, notes: s.notes.filter((x) => x.frame < t) },
      {
        ...s,
        start: t,
        fade: 0,
        id: crypto.randomUUID(),
        notes: s.notes.filter((x) => x.frame >= t),
      },
    );
    change({ ...p, scenes: arr });
  }
  async function job(label: string, fn: () => Promise<void>) {
    B(label);
    play(false);
    E("");
    try {
      await fn();
    } catch (e) {
      E((e as Error).message);
    } finally {
      B("");
    }
  }
  function load(q: Project) {
    past.current = [];
    future.current = [];
    set(q);
    mark(!q.version);
    F(0);
    D("");
    M("Edit");
    T("Scene");
    Z(1);
    play(false);
  }
  async function save(q = p) {
    const saved = await api("save", q);
    setDocs((d) => [saved, ...d.filter((x) => x.id !== saved.id)]);
    set(saved);
    mark(false);
    return saved;
  }
  useEffect(() => {
    job("Opening local projects", async () => {
      const idx = await api("index");
      setE(idx.episodes);
      setDocs(idx.projects);
      if (idx.projects.length) load(idx.projects[0]);
      else load(await save(fresh("The Last Light", await api("demo"))));
    });
  }, []);
  function openProject(fn: () => Promise<Project>) {
    if (dirty && !confirm("Discard unsaved changes?")) return;
    job("Opening project", async () => load(await fn()));
  }
  function toggle() {
    if (!s) return;
    if (f === length - 1) F(0);
    play(!playing);
  }
  useEffect(() => {
    if (!playing) return;
    const start = performance.now();
    let id = 0;
    function tick(t: number) {
      const n = f + Math.floor((t - start) * 0.024);
      F(Math.min(n, length - 1));
      if (n >= length - 1) play(false);
      else id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing, length]);
  useEffect(() => {
    const r = rail.current;
    if (
      r &&
      length &&
      ((f / length) * r.scrollWidth > r.scrollLeft + r.clientWidth - 2 ||
        (f / length) * r.scrollWidth < r.scrollLeft)
    )
      r.scrollLeft = (f / length) * r.scrollWidth;
  }, [f]);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (busy) return;
      if (e.key === "Escape") {
        D("");
        E("");
      }
      if (modal) return;
      if ((e.metaKey || e.ctrlKey) && e.key === "s") {
        e.preventDefault();
        job("Saving", async () => {
          await save();
        });
        return;
      }
      if (
        ["INPUT", "TEXTAREA", "SELECT"].includes(
          (e.target as HTMLElement).tagName,
        )
      )
        return;
      if (e.code === "Space") {
        e.preventDefault();
        toggle();
      }
      if (e.key === "ArrowRight") seek(f + 1);
      if (e.key === "ArrowLeft") seek(f - 1);
      if (e.key === "s") split();
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        undo(!e.shiftKey);
      }
    }
    function leave(e: BeforeUnloadEvent) {
      if (dirty || busy) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener("keydown", key);
    window.addEventListener("beforeunload", leave);
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("beforeunload", leave);
    };
  });
  function importFiles(files: File[]) {
    if (!files.length) return;
    job("Preparing local media", async () => {
      let arr = scenes;
      for (const item of files) {
        const x = await api("import", item);
        arr = [...arr, { ...x, title: item.name.replace(/\.[^.]+$/, "") }];
        change({ ...p, scenes: arr });
      }
      F(length);
      T("Scene");
    });
  }
  function choose(j: number) {
    seek(starts[j]);
    T("Scene");
    if (mode === "Storyboard") M("Edit");
  }
  function trimGrip(e: React.PointerEvent, j: number, edge: "start" | "end") {
    e.preventDefault();
    e.stopPropagation();
    const initial = e.clientX,
      ratio = length / rail.current!.scrollWidth,
      original = scenes[j];
    let value = original[edge];
    const target = e.currentTarget as HTMLElement;
    const update = (ev: PointerEvent) => {
      const delta = Math.round((ev.clientX - initial) * ratio);
      const minSpan = (j ? original.fade : 0) + (scenes[j + 1]?.fade || 0) + 1;
      value =
        edge === "start"
          ? clamp(original.start + delta, original.end - minSpan)
          : clamp(
              original.end + delta,
              original.frames,
              original.start + minSpan,
            );
      target.textContent = String(value);
      target.style.transform =
        "translateX(" + (value - original[edge]) / ratio + "px)";
    };
    const finish = () => {
      window.removeEventListener("pointermove", update);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      target.textContent = "";
      target.style.transform = "";
      if (value !== original[edge]) {
        change({
          ...p,
          scenes: scenes.map((x, k) => (k === j ? { ...x, [edge]: value } : x)),
        });
        F(starts[j]);
      }
    };
    window.addEventListener("pointermove", update);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }
  function scrub(e: React.PointerEvent) {
    const r = e.currentTarget.getBoundingClientRect();
    seek(((e.clientX - r.left) / r.width) * length);
  }
  const dragProps = (j: number) => ({
    draggable: true,
    onDragStart: () => {
      drag.current = j;
    },
    onDragOver: (e: React.DragEvent) => e.preventDefault(),
    onDrop: () => {
      move(drag.current, j);
      drag.current = -1;
    },
    onDragEnd: () => (drag.current = -1),
  });
  const upload = (
    <button className="soft" onClick={() => input.current?.click()}>
      <Upload /> Import media
    </button>
  );
  const title = (
    <>
      <b className="logo">
        <i />
        <i />
        <i />
      </b>
      <strong className="brand">Studio</strong>
    </>
  );
  return (
    <main
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!busy && !modal) importFiles(Array.from(e.dataTransfer.files));
      }}
    >
      <input
        hidden
        ref={input}
        type="file"
        multiple
        accept=".mp4,.mov,.webm,.jpg,.png,.jpeg,.webp"
        onChange={(e) => {
          importFiles(Array.from(e.target.files || []));
          e.target.value = "";
        }}
      />
      <header>
        {title}
        <span className="sep" />
        <button className="project" onClick={() => D("Projects")}>
          {p.title}
          <ChevronDown />
        </button>
        <nav>
          {["Storyboard", "Edit", "Review"].map((x, j) => (
            <button
              className={mode === x ? "active" : ""}
              key={x}
              onClick={() => {
                M(x);
                play(false);
              }}
            >
              {[<LayoutGrid />, <GalleryHorizontalEnd />, <MessageSquare />][j]}
              {x}
            </button>
          ))}
        </nav>
        <div className="end">
          <button
            onClick={() =>
              job("Saving", async () => {
                await save();
              })
            }
            disabled={!dirty}
          >
            {dirty ? (
              <>
                <Save /> Save
              </>
            ) : (
              <>
                <Check /> Saved
              </>
            )}
          </button>
          <a href="/classic" title="Production tools" target="_blank">
            <PanelsTopLeft />
            <span> Tools</span>
          </a>
          <button
            className="primary"
            disabled={!s}
            onClick={() => D("Export cut")}
          >
            <Download />
            Export
          </button>
        </div>
      </header>
      <section className="workspace">
        <aside>
          <h3>
            Scenes <small>{num(scenes.length)}</small>
            <div className="end">
              <Icon label="Open projects" onClick={() => D("Projects")}>
                <FolderOpen />
              </Icon>
              <Icon label="Import media" onClick={() => input.current?.click()}>
                <Plus />
              </Icon>
            </div>
          </h3>
          <div className="list">
            {scenes.map((x, j) => (
              <button
                {...dragProps(j)}
                key={x.id}
                onClick={() => choose(j)}
                className={"row " + (i === j ? "chosen" : "")}
              >
                <div className="thumb">
                  <img src={media(x, "jpg")} />
                  <em>{num(j + 1)}</em>
                </div>
                <div>
                  <strong>{x.title}</strong>
                  <small>
                    {tc(span(x)).slice(3)}{" "}
                    {x.notes.length ? " • " + x.notes.length + " notes" : ""}
                  </small>
                </div>
                <GripVertical />
              </button>
            ))}
          </div>
          <footer>
            <button
              className="soft"
              style={{ marginBottom: 8 }}
              onClick={() => {
                setDirection("");
                D("New scene");
              }}
            >
              <Plus />
              New scene
            </button>
            {upload}
          </footer>
        </aside>
        {mode === "Storyboard" ? (
          <div className="boards">
            {scenes.map((x, j) => (
              <button key={x.id} {...dragProps(j)} onClick={() => choose(j)}>
                <img src={media(x, "jpg")} />
                <strong>
                  {num(j + 1)}　{x.title}
                </strong>
                <p>{x.prompt || x.kind}</p>
              </button>
            ))}
            {upload}
          </div>
        ) : (
          <article>
            <h3>
              <MonitorPlay />
              Viewer <small>1280 × 720　 24 fps</small>
              <div className="end">
                <Icon label="Safe areas" onClick={() => S(!safe)}>
                  <Scan color={safe ? "#ffbb64" : undefined} />
                </Icon>
                <Icon
                  label="Fullscreen"
                  onClick={() => screen.current?.requestFullscreen()}
                >
                  <Maximize />
                </Icon>
              </div>
            </h3>
            <div
              className="view"
              ref={screen}
              onDoubleClick={() => screen.current?.requestFullscreen()}
            >
              {s ? (
                <div className="picture" onClick={toggle}>
                  {overlap && (
                    <Player
                      key={scenes[i - 1].id}
                      s={scenes[i - 1]}
                      frame={f - starts[i - 1]}
                      playing={playing}
                      mute={muted}
                      opacity={1}
                      audioFactor={1 - at / s.fade}
                    />
                  )}
                  <Player
                    key={s.id}
                    s={s}
                    frame={at}
                    playing={playing}
                    mute={muted}
                    opacity={overlap ? at / s.fade : 1}
                  />
                  {safe && <div className="safe" />}
                </div>
              ) : (
                upload
              )}
            </div>
            <div className="transport">
              <time>
                {tc(f)} <small>/ {tc(length)}</small>
              </time>
              <div className="center">
                <Icon
                  label="Previous scene"
                  onClick={() => seek(starts[Math.max(0, i - 1)])}
                >
                  <SkipBack />
                </Icon>
                <Icon label="Previous frame" onClick={() => seek(f - 1)}>
                  <ChevronLeft />
                </Icon>
                <button
                  className="play"
                  aria-label={playing ? "Pause" : "Play"}
                  onClick={toggle}
                >
                  {playing ? <Pause /> : <Play />}
                </button>
                <Icon label="Next frame" onClick={() => seek(f + 1)}>
                  <ChevronRight />
                </Icon>
                <Icon
                  label="Next scene"
                  onClick={() => seek(starts[i + 1] ?? length - 1)}
                >
                  <SkipForward />
                </Icon>
              </div>
              <div className="end">
                <Icon label="Monitor sound" onClick={() => mute(!muted)}>
                  {muted ? <VolumeX /> : <Volume2 />}
                </Icon>
              </div>
            </div>
          </article>
        )}
        <aside>
          {s && (
            <>
              <h3>
                {mode === "Review" ? (
                  <>
                    <MessageSquare />
                    Review
                  </>
                ) : (
                  <>
                    <SlidersHorizontal />
                    Inspector
                  </>
                )}
                <small className="end">Scene {num(i + 1)}</small>
              </h3>
              <div className="props">
                {mode === "Review" ? (
                  <>
                    <label>Note at {tc(f)}</label>
                    <textarea
                      value={note}
                      placeholder="What needs attention?"
                      onChange={(e) => N(e.target.value)}
                    />
                    <button
                      className="soft"
                      disabled={!note.trim()}
                      onClick={() => {
                        edit({
                          notes: [
                            ...s.notes,
                            { frame: s.start + at, text: note },
                          ],
                        });
                        N("");
                      }}
                    >
                      <Plus />
                      Add note
                    </button>
                    {s.notes.map((n, k) => (
                      <div key={k} className="review">
                        <button
                          disabled={n.frame < s.start || n.frame >= s.end}
                          onClick={() => seek(starts[i] + n.frame - s.start)}
                        >
                          {tc(n.frame)} · {n.text}
                        </button>
                        <Icon
                          label="Resolve"
                          onClick={() =>
                            edit({ notes: s.notes.filter((_, j) => j !== k) })
                          }
                        >
                          <Check />
                        </Icon>
                      </div>
                    ))}
                  </>
                ) : (
                  <>
                    <div className="tabs">
                      {["Scene", "Audio"].map((x) => (
                        <button
                          className={tab === x ? "active" : ""}
                          key={x}
                          onClick={() => T(x)}
                        >
                          {x}
                        </button>
                      ))}
                    </div>
                    {tab === "Audio" ? (
                      <>
                        <label>Clip gain · {s.gain}%</label>
                        <input
                          type="range"
                          min={0}
                          max={100}
                          value={s.gain}
                          onChange={(e) => edit({ gain: +e.target.value })}
                        />
                        <button
                          className="soft"
                          onClick={() => edit({ gain: s.gain ? 0 : 100 })}
                        >
                          {s.gain ? "Mute clip" : "Restore volume"}
                        </button>
                        <p>
                          Changes apply to this scene in playback and export.
                        </p>
                      </>
                    ) : (
                      <>
                        <label>Scene name</label>
                        <input
                          value={s.title}
                          onChange={(e) => edit({ title: e.target.value })}
                        />
                        <label>Direction</label>
                        <textarea
                          value={s.prompt}
                          placeholder="Describe this shot…"
                          onChange={(e) => edit({ prompt: e.target.value })}
                        />
                        <button
                          className="soft"
                          disabled={!s.prompt.trim()}
                          onClick={() => {
                            setDirection(s.prompt);
                            D("Generate take");
                          }}
                        >
                          <Clapperboard />
                          Generate take
                        </button>
                        <hr />
                        <label>
                          Source trim <small className="end">frames</small>
                        </label>
                        <div className="pair">
                          {(["start", "end"] as const).map((key, j) => (
                            <div key={key}>
                              {j ? "Out" : "In"}
                              <input
                                type="number"
                                key={s.id + s[key]}
                                defaultValue={s[key]}
                                min={0}
                                max={s.frames}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter") e.currentTarget.blur();
                                }}
                                onBlur={(e) => {
                                  const v = +e.target.value;
                                  if (
                                    !Number.isInteger(v) ||
                                    (j
                                      ? v <= s.start || v > s.frames
                                      : v < 0 || v >= s.end)
                                  ) {
                                    e.target.value = String(s[key]);
                                    return;
                                  }
                                  if (v !== s[key]) {
                                    edit({ [key]: v });
                                    F(starts[i]);
                                  }
                                }}
                              />
                            </div>
                          ))}
                        </div>
                        <label>Incoming transition</label>
                        <select
                          disabled={!i}
                          value={i ? s.fade : 0}
                          onChange={(e) => {
                            edit({ fade: +e.target.value });
                            F(starts[i] + s.fade - Number(e.target.value));
                          }}
                        >
                          <option value="0">Cut</option>
                          {i > 0 && ![0, 6, 12, 24].includes(s.fade) && (
                            <option value={s.fade}>
                              Dissolve · {s.fade} frames
                            </option>
                          )}
                          <option value="6">Dissolve · 0.25 s</option>
                          <option value="12">Dissolve · 0.5 s</option>
                          <option value="24">Dissolve · 1 s</option>
                        </select>
                      </>
                    )}
                  </>
                )}
              </div>
            </>
          )}
        </aside>
      </section>
      <section className="timeline">
        <h3>
          <span>Timeline</span>
          <small>{tc(length)}</small>
          <b className="sep" />
          <Icon
            label="Undo"
            disabled={!past.current.length}
            onClick={() => undo()}
          >
            <Undo2 />
          </Icon>
          <Icon
            label="Redo"
            disabled={!future.current.length}
            onClick={() => undo(false)}
          >
            <Redo2 />
          </Icon>
          <b className="sep" />
          <Icon
            label="Split at playhead (S)"
            disabled={
              !s || at <= s.fade || span(s) - at <= (scenes[i + 1]?.fade || 0)
            }
            onClick={split}
          >
            <Scissors />
          </Icon>
          <Icon
            label="Duplicate"
            disabled={!s}
            onClick={() => {
              const a = [...scenes];
              a.splice(i + 1, 0, { ...s, fade: 0, id: crypto.randomUUID() });
              change({ ...p, scenes: a });
              F(starts[i] + span(s));
            }}
          >
            <Copy />
          </Icon>
          <Icon
            label="Remove"
            disabled={!s}
            onClick={() =>
              change({ ...p, scenes: scenes.filter((_, j) => i !== j) })
            }
          >
            <Trash2 />
          </Icon>
          <Icon
            label="Move earlier"
            disabled={!i}
            onClick={() => move(i, i - 1)}
          >
            <ArrowUp />
          </Icon>
          <Icon
            label="Move later"
            disabled={i >= scenes.length - 1}
            onClick={() => move(i, i + 1)}
          >
            <ArrowDown />
          </Icon>
          <div className="end">
            <Icon label="Zoom out" onClick={() => Z(Math.max(1, zoom / 2))}>
              <ZoomOut />
            </Icon>
            <input
              aria-label="Timeline zoom"
              type="range"
              min="1"
              max="8"
              value={zoom}
              onChange={(e) => Z(+e.target.value)}
            />
            <Icon label="Zoom in" onClick={() => Z(Math.min(8, zoom * 2))}>
              <ZoomIn />
            </Icon>
          </div>
        </h3>
        <div className="tracks">
          <div className="heads">
            <small>24 FPS</small>
            <div>
              <Film />
              Video
            </div>
            <div>
              <AudioLines />
              Audio
            </div>
          </div>
          <div className="scroll" ref={rail}>
            <div className="track" style={{ width: zoom * 100 + "%" }}>
              <div
                className="ruler"
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId);
                  scrub(e);
                }}
                onPointerMove={(e) => {
                  if (e.buttons) scrub(e);
                }}
              >
                {Array.from({ length: 12 * zoom }, (_, j) => (
                  <small key={j}>
                    {tc(Math.round((length * j) / (12 * zoom))).slice(3, 8)}
                  </small>
                ))}
              </div>
              {scenes.map((x, j) => {
                const style = {
                  left: (starts[j] / length) * 100 + "%",
                  width:
                    (((starts[j + 1] ?? length) - starts[j]) / length) * 100 +
                    "%",
                };
                return (
                  <React.Fragment key={x.id}>
                    <button
                      className={"film " + (j === i ? "current" : "")}
                      style={{
                        ...style,
                        backgroundImage: "url(" + media(x, "jpg") + ")",
                      }}
                      {...dragProps(j)}
                      onClick={(e) => {
                        choose(j);
                        const r = e.currentTarget.getBoundingClientRect();
                        seek(
                          starts[j] +
                            Math.floor(
                              ((e.clientX - r.left) / r.width) *
                                ((starts[j + 1] ?? length) - starts[j]),
                            ),
                        );
                      }}
                    >
                      <em>
                        {num(j + 1)}　{x.title}
                      </em>
                      {x.fade > 0 && j > 0 && <SquareSplitHorizontal />}
                    </button>
                    {j === i &&
                      (["start", "end"] as const).map((edge) => (
                        <span
                          className="grip"
                          title={"Trim " + edge}
                          key={edge}
                          style={{
                            left:
                              "calc(" +
                              (edge === "start"
                                ? style.left
                                : ((starts[j + 1] ?? length) / length) * 100 +
                                  "%") +
                              " - 5px)",
                          }}
                          onPointerDown={(e) => trimGrip(e, j, edge)}
                        />
                      ))}
                    <button
                      className="wave"
                      title={"Edit audio · " + x.title}
                      style={style}
                      onClick={() => {
                        choose(j);
                        T("Audio");
                        M("Edit");
                      }}
                    >
                      <Wave s={x} />
                    </button>
                  </React.Fragment>
                );
              })}
              <div
                className="needle"
                style={{ left: (length ? (f / length) * 100 : 0) + "%" }}
              />
            </div>
          </div>
        </div>
      </section>
      {modal && (
        <div className="overlay">
          <section className="dialog">
            <h3>
              {modal}
              <div className="end">
                <Icon label="Close" onClick={() => D("")}>
                  <X />
                </Icon>
              </div>
            </h3>
            {modal === "Projects" ? (
              <>
                <button
                  className="soft"
                  onClick={() => openProject(async () => fresh())}
                >
                  <Plus />
                  New film
                </button>
                <label>Current title</label>
                <input
                  value={p.title}
                  onChange={(e) => change({ ...p, title: e.target.value })}
                />
                <label>Saved locally</label>
                {docs.map((x) => (
                  <button
                    className="entry"
                    key={x.id}
                    onClick={() => openProject(async () => x)}
                  >
                    <Film />
                    {x.title} · {x.scenes.length} scenes
                  </button>
                ))}
                {episodes.map((x) => (
                  <button
                    key={x}
                    className="entry"
                    onClick={() =>
                      openProject(async () =>
                        fresh(x, await api("episode", { name: x })),
                      )
                    }
                  >
                    Import episode · {x}
                  </button>
                ))}
              </>
            ) : ["Generate take", "New scene"].includes(modal) ? (
              <>
                <label>Production style</label>
                <select
                  value={studio}
                  onChange={(e) => setStudio(e.target.value)}
                >
                  {["cinema", "anime", "documentary", "animation", "drama"].map(
                    (x) => (
                      <option key={x}>{x}</option>
                    ),
                  )}
                </select>
                {modal === "Generate take" && (
                  <label>
                    <input
                      type="checkbox"
                      style={{ width: 16 }}
                      checked={guided}
                      onChange={(e) => setGuided(e.target.checked)}
                    />
                    Use trimmed opening frame as reference
                  </label>
                )}
                <label>Shot description</label>
                <textarea
                  autoFocus
                  value={direction}
                  onChange={(e) => setDirection(e.target.value)}
                />
                <p>
                  Generate from text using your local models, up to two renders
                  per shot.{" "}
                  {modal === "Generate take"
                    ? "Replaces this clip and resets trims and notes. Undo restores the original."
                    : "Adds a clip to the end of the timeline."}
                </p>
                <button
                  className="primary"
                  disabled={!direction.trim()}
                  onClick={() =>
                    job("Generating local take", async () => {
                      const add = modal === "New scene";
                      const x = await api("generate", {
                        title: add
                          ? "Scene " + num(scenes.length + 1)
                          : s.title,
                        prompt: direction,
                        reference:
                          !add && guided
                            ? { id: s.media, frame: s.start }
                            : null,
                        studio,
                      });
                      x.prompt = direction;
                      if (add) {
                        change({ ...p, scenes: [...scenes, x] });
                        F(length);
                      } else {
                        edit({ ...x, fade: s.fade });
                        F(starts[i]);
                      }
                      D("");
                    })
                  }
                >
                  Generate take
                </button>
              </>
            ) : modal === "Export cut" ? (
              <>
                <p>
                  {p.title} · {tc(length)}
                  <br />
                  1280 × 720 · 24 fps · H.264 / AAC
                </p>
                <button
                  className="primary"
                  onClick={() =>
                    job("Encoding MP4", async () => {
                      const v = await api("render", p);
                      download(v.file);
                      D("Export ready");
                    })
                  }
                >
                  Render MP4
                </button>
              </>
            ) : (
              <a
                className="primary"
                download={p.title + ".mp4"}
                href={"/media/" + file}
              >
                <Download />
                Download MP4
              </a>
            )}
          </section>
        </div>
      )}
      {busy && (
        <div className="overlay">
          <strong>
            <LoaderCircle className="spinner" /> {busy}…
          </strong>
        </div>
      )}
      {error && (
        <button className="error" onClick={() => E("")}>
          {error}
          <X />
        </button>
      )}
    </main>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
