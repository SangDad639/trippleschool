"""Local editing pass. Run as a subprocess so the shared Triple Viral renderer stays unchanged."""
import json
import math
import re
import subprocess
import sys
from pathlib import Path
import providers  # adds the installed Triple Viral runtime to sys.path
from PIL import Image, ImageDraw
from opus_stages import SCENES, OpusStage
from visual_story import TEXT_MODES, RIGS, HOST_MODES, insert_for, prepare_visuals
from triple_bot_app.motion_toon import render as rt


def playback_speed(duration, target):
    # Prefer a slightly longer clip over rushed or truncated dialogue.
    return min(1.08, max(1., duration / target))


def edits(shot, rhythm):
    if rhythm == 'classic':
        return []
    gap = {'calm': 4.6, 'brisk': 2.8, 'rapid': 1.8}[rhythm]
    points, last = [], 0.
    while last + gap < shot.length - .6:
        target = last + gap
        near = [p for p in shot.phrase_t if abs(p-target) < gap*.27 and p < shot.length-.7]
        last = min(near, key=lambda p: abs(p-target)) if near else target
        points.append(last)
    return points


class CutRenderer(rt.Renderer):
    def __init__(self, plan, run):
        super().__init__(plan, run)
        opts = json.loads((run / 'cut.json').read_text(encoding='utf8'))
        self.rhythm, self.paper = opts['rhythm'], opts['paper']
        self.mode = opts.get("mode", "Story")
        self.stage = OpusStage(self.mode) if self.mode in SCENES else None
        prepare_visuals(plan, self.mode)
        self.markers = {}
        self.text_rows = [(bi, pi) for bi, beat in enumerate(plan.beats) for pi in range(len(beat.phrases))]

    def text_frame(self, shot, lt):
        bg = {"TypePop": "#f85024", "TypeBold": "#101c30", "Chat": "#12182a", "TypeNote": "#f6edde"}
        k = max(0, sum(lt >= stamp for stamp in shot.phrase_t)-1)
        age = max(0, lt-shot.phrase_t[k])
        u = min(1, age/.24)
        tag = f"b{shot.index:02}_sub{k}"
        if self.stage:
            if shot.beat.set == "host":
                frame, y = self.stage.at(shot.t0 + lt), self.stage.y
            else:
                world, heads = self.world(shot, lt)
                frame, y = self.camera(world, shot, lt, heads), 1450
            layer = self.layer(tag)
            if layer:
                scale = min(1, 427 / layer[0].height, 893 / layer[0].width)
                shift = int(65 * (1-rt.cubic(u)))
                self.centred(frame, tag, 540, y+shift, scale*(.87+.13*rt.back(u)))
            return frame
        frame = Image.new("RGBA", (rt.W, rt.H), bg[self.mode])
        d = ImageDraw.Draw(frame)
        if self.mode == "Chat":
            n = self.text_rows.index((shot.index,k))
            y = 1420+int((1-rt.cubic(u))*90)
            for bi,pi in reversed(self.text_rows[max(0,n-3):n+1]):
                name = f"b{bi:02}_sub{pi}"
                row = self.layer(name)
                if not row:
                    continue
                im = row[0]
                y -= im.height
                if y < 180:
                    break
                frame.alpha_composite(im,(rt.W-55-im.width if bi%2 else 55,y))
                y -= 36
            return frame
        if self.mode == "TypeNote":
            for y in range(0,rt.H,110):
                d.line((0,y,rt.W,y), fill="#e2d4bf", width=3)
            d.line((140,1390,140+int(790*rt.cubic(min(1,age/.55))),1360),fill="#ea7958",width=18)
        elif self.mode == "TypeBold":
            d.rectangle((90,400,280,420),fill="#c0ee70")
            d.rectangle((90,1440,90+int(890*lt/shot.length),1452),fill="#c0ee70")
        else:
            for i in range(24):
                a = i*math.pi/12+lt*.07
                d.line((540+480*math.cos(a),960+480*math.sin(a),540+1250*math.cos(a),960+1250*math.sin(a)),fill="#ff6c31",width=25)
        self.centred(frame,tag,540,935,.8+.2*rt.back(u),5 if self.mode=="TypePop" else 0)
        return frame

    def insert_frame(self, shot, lt, prop, u):
        frame = Image.new("RGBA", (rt.W, rt.H), "#c9e4e9")
        d = ImageDraw.Draw(frame)
        for j in range(0,rt.H,88):
            d.line((0,j,rt.W,j),fill="#f6faf8",width=3)
            d.line((j,0,j,rt.H),fill="#f6faf8",width=3)
        if prop == "@clock":
            d.ellipse((211,510,869,1168),fill="#fff7de",outline="#243849",width=24)
            for i in range(12):
                a = i*math.pi/6
                d.line((540+260*math.sin(a),839-260*math.cos(a),540+303*math.sin(a),839-303*math.cos(a)),fill="#243849",width=13)
            d.line((540,839,682,880),fill="#192740",width=30)
            d.line((540,839,540+245*math.sin(math.pi*u),839-245*math.cos(math.pi*u)),fill="#dc503c",width=18)
            d.ellipse((519,818,561,860),fill="#192740")
        elif re.search("phone|mobile|screen",prop,re.I):
            # Keep the screen visible during a search, then show its result on the return cut.
            show = "ยื่น" in "".join(p.say for p in shot.beat.phrases)
            y = 350 + round(125*(1-rt.cubic(min(1,u*5))))
            d.rounded_rectangle((291,y,789,y+910),70,fill="#162737")
            d.rounded_rectangle((314,y+24,766,y+880),55,fill="#f7faf7")
            d.rounded_rectangle((466,y+43,614,y+69),13,fill="#162737")
            d.rounded_rectangle((342,y+110,738,y+205),43,fill="#d6e7e9")
            d.ellipse((373,y+135,407,y+169),outline="#334657",width=7)
            d.line((403,y+165,420,y+183), fill="#334657",width=7)
            width = 225 if show else int(225*rt.cubic(min(1,u*2)))
            d.rounded_rectangle((448,y+150,449+width,y+166),8,fill="#475e70")
            for j in range(4):
                v = y+248+j*146
                selected = show and j==1
                if not show and u<.22+j*.12:
                    continue
                if selected:
                    d.rounded_rectangle((331,v-18,749,v+116),18,fill="#ffdfa1",outline="#e6882e",width=6)
                d.rounded_rectangle((352,v,443,v+90),20,fill=("#31b1a3","#fb9053","#758cdf","#c494ce")[j])
                for n in range(3):
                    d.rounded_rectangle((466,v+8+27*n,703-n*34,v+21+27*n),6,fill="#304055" if n==0 else "#8fa2af")
            if show:
                x=661
                cy=y+426
                radius=22+int(44*u)
                d.ellipse((x-radius,cy-radius,x+radius,cy+radius),outline="#e35535",width=9)
        else:
            im = rt.img(str(self.part(f"prop__{prop}")))
            scale = min(860/im.width,920/im.height)*(.8+.16*rt.back(min(1,u*5))+.04*u)
            rt.paste_center(frame,rt.scale_by(im,scale),540,823)
        i = max(0,sum(lt>=s for s in shot.phrase_t)-1)
        self.fixed(frame,f"b{shot.index:02}_sub{i}")
        return frame

    def frame(self, shot, lt):
        if shot.beat is not None:
            if self.mode in TEXT_MODES or self.mode in HOST_MODES:
                return self.text_frame(shot,lt)
            insert = insert_for(shot, lt)
            if insert:
                return self.insert_frame(shot,lt,*insert)
        return super().frame(shot,lt)

    def centred(self, frame, name, cx, cy, *args, **kwargs):
        if self.paper and '_pop' in name:
            cy = max(cy, 410)
        return super().centred(frame, name, cx, cy, *args, **kwargs)

    def camera(self, frame, shot, lt, heads):
        # A new speaker takes priority over the periodic reframing.
        closes = [cue for cue in shot.beat.cues if cue.t=="close" and cue.who in heads
                  and rt.cue_time(shot,cue.at)<=lt]
        if closes and not shot.beat.card:
            cue = max(closes,key=lambda q:q.at)
            age = lt-rt.cue_time(shot,cue.at)
            if age < {"rapid":1.5,"brisk":2.35,"calm":3.6,"classic":2.35}[self.rhythm]:
                x,top,feet = heads[cue.who]
                z = 1.87+.07*min(age,1.5)
                left = max(0,min(rt.W-rt.W/z,x-rt.W/(2*z)))
                upper = max(0,min(rt.H-rt.H/z,top+.18*(feet-top)-rt.H*.4/z))
                return frame.transform(frame.size,Image.Transform.AFFINE,(1/z,0,left,0,1/z,upper),resample=Image.Resampling.BICUBIC)
        if shot.index not in self.markers:
            self.markers[shot.index] = edits(shot, self.rhythm)
        points = self.markers[shot.index]
        n = sum(t <= lt for t in points)
        if n % 3 == 0 and self.paper and heads and not shot.beat.card and not any(
            c.t in ('close','prop') for c in shot.beat.cues) and not shot.beat.props:
            k = .83
            return frame.transform(frame.size, Image.Transform.AFFINE, (k,0,rt.W*(1-k)/2,0,k,rt.H*(1-k)*.69),
                                   Image.Resampling.BILINEAR)
        if n % 3 == 0:
            return super().camera(frame, shot, lt, heads)
        # Cut the stage before captions and graphics, never crop the text.
        age = lt - points[n-1]
        z = (1.32 if n%3 == 1 else 1.59) + .03*min(1, age)
        x,y = .5,.44
        if heads and not shot.beat.card:
            actors = list(heads.values())
            cx, top, feet = actors[(shot.index+n)%len(actors)]
            x,y = cx/rt.W, (top + .28*(feet-top))/rt.H
            if len(actors)>1 and n%3==1:
                x = .5
        if shot.beat.card:
            z,y = 1.16,.56
        k=1/z
        left = min(1-k,max(0,x-k/2))*rt.W
        top = min(1-k,max(0,y-k/2))*rt.H
        return frame.transform(frame.size,Image.Transform.AFFINE,(k,0,left,0,k,top),Image.Resampling.BILINEAR)

    def screen(self, frame, shot, lt, heads):
        if self.paper:
            prop_time = min((rt.cue_time(shot,c.at) for c in shot.beat.cues if c.t=='prop'),default=shot.length)
            if not shot.beat.props and lt < prop_time:
                self.fixed(frame, f'sign{shot.index}', lt/.22)
        super().screen(frame, shot, lt, heads)


if __name__ in ('__main__','__mp_main__'):
    rt.Renderer = CutRenderer
    rt.FPS = 24

if __name__ == '__main__':
    run = Path(sys.argv[1])
    plan = rt.Plan.model_validate(json.loads((run/'plan.json').read_text(encoding='utf-8-sig'))['plan'])
    options = json.loads((run/'cut.json').read_text(encoding='utf8'))
    target = options['seconds']
    raw, out = run/'staged.mp4', run/'clip-working.mp4'
    if options['mode'] in RIGS:
        from thinking_stage import render
        render(plan, run, raw, options['rhythm'], mode=options['mode'])
    else:
        rt.render(plan,run,raw,lambda _: None)
    # Use the encoded duration, including any frame rounding by the selected renderer.
    speed = playback_speed(rt.dur(raw), target)
    if speed < 1.01:
        raw.replace(out)
    else:
        subprocess.run([rt.FFMPEG,'-v','error','-y','-i',str(raw),'-vf',f'setpts=PTS/{speed},fps=30',
            '-af',f'atempo={speed}','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',
            '-c:a','aac','-b:a','160k','-movflags','+faststart',str(out)],check=True)
        raw.unlink()
