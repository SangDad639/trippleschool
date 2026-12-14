import sys, json, subprocess, numpy as np
from faster_whisper import WhisperModel
src, out = sys.argv[1], sys.argv[2]
pcm = subprocess.run(['ffmpeg','-v','error','-i',src,'-vn','-ac','1','-ar','16000','-f','s16le','-'],capture_output=True,check=True).stdout
audio = np.frombuffer(pcm,dtype=np.int16).astype(np.float32)/32768
model = WhisperModel('large-v3', device='cpu', compute_type='int8', cpu_threads=8)
segs, info = model.transcribe(audio, language='en', beam_size=5, word_timestamps=True, vad_filter=False)
lines = [{"start":round(s.start,2),"end":round(s.end,2),"text":s.text.strip(),
          "words":[{"w":w.word.strip(),"s":round(w.start,2),"e":round(w.end,2)} for w in s.words]} for s in segs]
json.dump(lines, open(out,'w',encoding='utf-8'), ensure_ascii=False, indent=1)
for l in lines: print(f"{l['start']:7.2f}-{l['end']:7.2f}  {l['text']}")
