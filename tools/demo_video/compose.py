"""장면 폴더의 프레임(타임스탬프 포함)을 30fps 영상으로 만들고, 표지와 끝 화면을 붙인다.
사용: python3 compose.py CAPDIR OUT.mp4 scene1 scene2 ... (title, end는 cards/ 의 PNG)
"""
import json, os, subprocess, sys
CAP, OUTFILE, SCENES = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), sys.argv[3:]
ENC = ['-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-r', '30', '-video_track_timescale', '15360']
FADE = 0.3

def ff(args):
    r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error'] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(r.stderr)

def still(png, dur, out):
    tmp = out[:-4] + '.part.mp4'
    vf = 'scale=1920:1080,format=yuv420p,loop=-1:1,trim=duration=%.3f,fade=t=in:st=0:d=%.2f,fade=t=out:st=%.3f:d=%.2f' % (dur, FADE, dur - FADE, FADE)
    ff(['-framerate', '30', '-i', png, '-vf', vf] + ENC + [tmp]); os.replace(tmp, out)

def scene(name, out):
    d = os.path.join(CAP, name); meta = json.load(open(os.path.join(d, 'frames.json')))
    t0, t1, fr = meta['t0'], meta['t1'], sorted(meta['frames'])
    first = max([f for f in fr if f[0] <= t0] or [fr[0]], key=lambda f: f[0])
    seq = [(t0, first[1])] + [f for f in fr if t0 < f[0] < t1]
    lines = ['ffconcat version 1.0']
    for i, (ts, fn) in enumerate(seq):
        nxt = seq[i + 1][0] if i + 1 < len(seq) else t1
        lines += ["file '%s'" % fn, 'duration %.4f' % max(nxt - ts, 0.0005)]
    lines.append("file '%s'" % seq[-1][1])
    lst = os.path.join(d, 'list.ffconcat'); open(lst, 'w').write('\n'.join(lines) + '\n')
    dur = t1 - t0
    vf = 'fps=30,scale=1920:1080:flags=lanczos,format=yuv420p,fade=t=in:st=0:d=%.2f,fade=t=out:st=%.3f:d=%.2f' % (FADE, dur - FADE, FADE)
    tmp = out[:-4] + '.part.mp4'
    ff(['-f', 'concat', '-safe', '0', '-i', lst, '-vf', vf, '-t', '%.3f' % dur] + ENC + [tmp]); os.replace(tmp, out)
    return dur

parts = []
for s in SCENES:
    out = os.path.join(CAP, s + '.mp4')
    if s.startswith('card:'):
        _, png, dur = s.split(':'); out = os.path.join(CAP, os.path.basename(png)[:-4] + '.mp4')
        still(png, float(dur), out)
    else:
        scene(s, out)
    parts.append(out)
lst = os.path.join(CAP, 'all.txt'); open(lst, 'w').write(''.join("file '%s'\n" % p for p in parts))
tmp = OUTFILE[:-4] + '.part.mp4'
ff(['-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', tmp]); os.replace(tmp, OUTFILE)
r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration,size', '-of', 'default=nw=1', OUTFILE], capture_output=True, text=True)
print(r.stdout.strip())
