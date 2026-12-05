"""Measure a local audio file's tempo, beats, onsets and RMS envelope with librosa."""
import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('NUMBA_CACHE_DIR', str(ROOT / '.cache/numba'))
os.environ.setdefault('LIBROSA_CACHE_DIR', str(ROOT / '.cache/librosa'))
os.environ.setdefault('LIBROSA_DATA_DIR', str(ROOT / '.cache/librosa-data'))


def analyze(path: Path) -> dict:
    import librosa
    import numpy as np
    y, sr = librosa.load(path, sr=22050, mono=True)
    if not y.size:
        raise ValueError('The input contains no audio samples.')
    hop = 512
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop)
    onset_frames = librosa.onset.onset_detect(onset_envelope=onset, sr=sr, hop_length=hop)
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    return {
        'source': str(path.resolve()), 'librosa_version': librosa.__version__,
        'duration_seconds': len(y) / sr, 'sample_rate': sr,
        'estimated_bpm': float(np.asarray(tempo).reshape(-1)[0]),
        'beat_seconds': librosa.frames_to_time(beats, sr=sr, hop_length=hop).tolist(),
        'onset_seconds': librosa.frames_to_time(onset_frames, sr=sr, hop_length=hop).tolist(),
        'rms': {'time_seconds': librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop).tolist(),
                'values': rms.tolist()},
        'note': 'Tempo and beat positions are estimates. Review sync against the actual audio before cutting.'
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT / 'output/audio-analysis.json')
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(ROOT):
        parser.error('Choose an output path inside the workspace.')
    data = analyze(args.input)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    print(f"{data['duration_seconds']:.2f}s; {data['estimated_bpm']:.2f} estimated BPM; {len(data['beat_seconds'])} beats -> {out}")


if __name__ == '__main__':
    main()
