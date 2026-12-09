"""capture4.py가 남긴 장면별 프레임(frames.json)을 30fps 장면 파일로 만든다.
사용: python3 encode.py OUTDIR 장면이름 ...
"""
import json, os, subprocess, sys
D, names = sys.argv[1], sys.argv[2:]
for nm in names:
    d = os.path.join(D, nm); m = json.load(open(os.path.join(d, 'frames.json')))
    t0, t1, fr = m['t0'], m['t1'], sorted(m['frames'])
    i0 = max([i for i, (ts, _) in enumerate(fr) if ts <= t0] or [0])
    lines, last = ['ffconcat version 1.0'], None
    for k in range(i0, len(fr)):
        ts, fn = fr[k]
        if ts >= t1:
            break
        du = (min(fr[k + 1][0], t1) if k + 1 < len(fr) else t1) - max(ts, t0)
        if du <= 0:
            continue
        lines += [f"file '{os.path.abspath(fn)}'", f'duration {du:.4f}']; last = os.path.abspath(fn)
    lines.append(f"file '{last}'")
    lst = os.path.join(d, 'list.ffconcat'); open(lst, 'w').write('\n'.join(lines) + '\n')
    tmp = os.path.join(D, nm + '.tmp.mp4')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-vf', 'fps=30,format=yuv420p',
                    '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-an', tmp], check=True)
    os.replace(tmp, os.path.join(D, nm + '.mp4'))
    print(nm, round(t1 - t0, 2), 's')
