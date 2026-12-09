"""encode.py가 만든 장면 영상 앞뒤에 표지와 끝 화면을 붙여 시연 영상 하나로 잇는다.
사용: python3 compose.py CAPDIR OUT.mp4 card:cards/title.png:3.5 first hide want more cook evidence month visit card:cards/end.png:3
card:PNG:초 는 1920x1080 PNG를 그 길이의 정지 영상으로 만들고, 나머지는 CAPDIR/<장면>.mp4를 그대로 쓴다.
"""
import os, subprocess, sys
CAP, OUT, PARTS = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), sys.argv[3:]
ENC = ['-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-an']   # encode.py와 같은 설정
files = []
for p in PARTS:
    if p.startswith('card:'):
        _, png, dur = p.split(':')
        out = os.path.join(CAP, os.path.basename(png)[:-4] + '.mp4')
        tmp = out[:-4] + '.tmp.mp4'
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', '30', '-i', png,
                        '-vf', f'scale=1920:1080,format=yuv420p,loop=-1:1,trim=duration={dur}'] + ENC + [tmp], check=True)
        os.replace(tmp, out)
    else:
        out = os.path.join(CAP, p + '.mp4')
    files.append(out)
lst = os.path.join(CAP, 'all.txt')
open(lst, 'w').write(''.join(f"file '{f}'\n" for f in files))
tmp = OUT[:-4] + '.tmp.mp4'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', tmp], check=True)
os.replace(tmp, OUT)
print(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', OUT], capture_output=True, text=True).stdout.strip(), 's')
