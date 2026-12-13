"""Beat map of the song: beats, downbeats (4/4), sections. Saves work/beatmap.json."""
import json
import librosa
import numpy as np

SONG = "audio/song.mp3"
BEATS_PER_BAR = 4
# Section starts (s) from the lyric transcript; rule = cut length in beats
SECTIONS = [
    (0.0, "intro_verse1", 8), (19.4, "pre1", 4), (29.1, "chorus1", 2), (55.0, "verse2", 8),
    (69.6, "pre2", 4), (78.4, "chorus2", 2), (104.0, "bridge", 16), (118.5, "breakdown", 1),
    (128.0, "final_chorus", 2), (156.0, "outro", 16),
]

y, sr = librosa.load(SONG, sr=22050, mono=True)
tempo, beats = librosa.beat.beat_track(y=y, sr=sr, start_bpm=152, tightness=400, units="time")
beats = np.asarray(beats, dtype=float)
onset = librosa.onset.onset_strength(y=y, sr=sr)
times = librosa.times_like(onset, sr=sr)
strength = np.interp(beats, times, onset)
# downbeat phase = beat offset (0..3) whose beats are loudest on average
phase = int(np.argmax([strength[p::BEATS_PER_BAR].mean() for p in range(BEATS_PER_BAR)]))
downbeats = beats[phase::BEATS_PER_BAR]
json.dump({"tempo": float(np.atleast_1d(tempo)[0]), "beats": beats.round(3).tolist(),
           "downbeats": downbeats.round(3).tolist(), "sections": SECTIONS},
          open("work/beatmap.json", "w"), indent=1)
print(f"tempo {float(np.atleast_1d(tempo)[0]):.1f} BPM, {len(beats)} beats, first downbeats {downbeats[:6].round(2).tolist()}")
