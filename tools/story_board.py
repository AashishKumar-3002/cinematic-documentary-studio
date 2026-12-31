"""Self-contained local shot sheets with framing sketches or actual take thumbnails."""
import base64
from html import escape
from io import BytesIO

from tools import video_reference


def sketch(size):
    # Abstract composition references only. The actual subject comes from the script.
    scale = {"wide":.58,"full":.96,"medium":1.52,"medium-close":2.05,"close":2.8,"insert":3.6}[size]
    y = 31+scale*21
    return f"""<svg viewBox="0 0 480 270" aria-label="Framing study" role="img">
    <rect width="480" height="270" fill="#263840"/>
    <path d="M0 164L88 100 240 190 355 120 480 150V270H0" fill="#47616a"/>
    <path d="M0 187H480V270H0" fill="#15242c"/>
    <g transform="translate(182 {y}) scale({scale})" fill="#e7c9a2">
    <circle r="22"/><path d="M-30 44Q0 10 30 44L38 113H22L17 222H4L0 121 -6 222H-21L-24 110H-38Z"/>
    </g><path d="M160 0V270M320 0V270M0 90H480M0 180H480" stroke="#fff" opacity=".19"/>
    <text x="16" y="250" fill="#fff" font-family="monospace" font-size="12">FRAMING STUDY</text></svg>"""


def thumbnail(image):
    image.thumbnail((768,432))
    data = BytesIO()
    image.save(data, "JPEG", quality=90)
    return '<img alt="Shot reference" src="data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()+'">'


def sheet(board, folder, title, *, review=None):
    cards = []
    for i,row in enumerate(board["shots"],1):
        if review:
            item = review["shots"][row["id"]]
            preview = thumbnail(video_reference.frame(folder/"takes"/item["video"],(row["frames"]//2)/24))
        elif row.get("image"):
            preview = thumbnail(video_reference.still(folder/row["image"]))
        elif row.get("clip"):
            preview = thumbnail(video_reference.frame(folder/row["clip"],(row["frames"]//2)/24))
        else:
            preview = sketch(row["size"])
        start,end = row["start"]/24,row["end"]/24
        link = "Continue" if row["follow"] else ("Open" if i==1 else "Cut")
        previous = "<p>Earlier beat · "+escape(row["previous"])+"</p>" if row["previous"] else ""
        world = row.get("world", {})
        detail = "<p>"+escape(row["photography"])+"</p>" if "photography" in row else ""
        if world:
            if "match_from" in world:
                link = "Match " + escape(world["match_from"])
            notes = escape(world["notes"]) or "No recurring entities in frame."
            tracks = []
            for name in world["tracks"]:
                label = escape(name.replace("--", " / "))
                if review:
                    evidence = item["world"][name]
                    origin = escape(evidence["anchor"] or "new reference")
                    label += f" · {origin}"
                    if evidence["anchor"]:
                        label += (f" · peak error {evidence['max_error']:.1f} / {evidence['limit']}"
                                  f" · frame {evidence['peak_frame']}")
                tracks.append(label)
            detail = f"<p>{notes}</p><small>" + "<br>".join(tracks) + "</small>"
        for line in row.get("dialogue", []):
            where = line["emotion"] if line["lead"] else "off screen"
            detail += (f"<p><small>{escape(line['speaker'])} · {escape(where)} · "
                       f"{line['start']/24:.2f}–{line['end']/24:.2f} s</small><br>"
                       f"{escape(line['text'])}</p>")
        cards.append(f"""<article>
        <header><b>{i:02} &nbsp; {link}</b><span>{start:.2f} – {end:.2f} s</span></header>
        <figure>{preview}</figure><h2>{escape(row['action'])}</h2>
        <small>{row['size']} &nbsp; / &nbsp; {row['camera']} &nbsp; / &nbsp; {row['gesture']}</small>
        <p>{escape(row['framing'])} {escape(row['performance'])}</p>{previous}{detail}</article>""")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
    <title>{escape(title)}</title><style>
    *{{box-sizing:border-box}}body{{margin:4vw auto;max-width:1080px;padding:0 24px;background:#f7f4ec;color:#14282c;
    font:16px/1.5 system-ui,sans-serif}}h1,h2{{font:normal 52px/1.06 Georgia,serif;letter-spacing:-.03em;margin:12px 0}}
    h2{{font-size:26px}}main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(390px,100%),1fr));gap:24px 36px}}
    header,small{{font:600 12px/1.5 monospace;text-transform:uppercase;letter-spacing:.06em;color:#954126}}
    header{{display:flex;justify-content:space-between}}article{{border-top:1px solid #748482;padding-top:12px;break-inside:avoid}}
    figure{{margin:12px 0}}img,svg{{width:100%;display:block;aspect-ratio:16/9;object-fit:contain;background:#11202b}}
    p{{color:#465b5e;font-size:15px;margin:8px 0 20px}}@media print{{main{{grid-template-columns:1fr 1fr}}}}
    </style><body><small>Studio &nbsp; / &nbsp; {escape(board['studio'])} &nbsp; / &nbsp; {escape(board['style'])}</small>
    <h1>{escape(title)}</h1><header>{len(cards)} shots · {board['frames']/24:.2f} seconds · 24 fps · {escape(board['planner'])}</header>
    <p>{escape(board["context"])} {escape(board['proof'])}</p><main>{''.join(cards)}</main></body></html>"""
