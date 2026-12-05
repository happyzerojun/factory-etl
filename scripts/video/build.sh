#!/bin/bash
# build.sh <video.mp4> <lines.tsv> <outdir> [패딩색]
#   video.mp4: 무음 녹화(docs/demo/demo.mp4), lines.tsv: 컷초 \t id \t 문장 (# 줄은 주석)
#   출력: <outdir>/video_1080.mp4 (1920x1080/30fps, 내레이션이 다 들어가도록 각 구간 끝을 정지 화면으로 늘림)
#         <outdir>/lines.tsv (늘린 영상 기준 시작초 \t id \t 문장 → narrated-demo-video 스킬 mix.sh 입력)
#   내레이션 길이는 실제 say로 녹음해 잰다. VOICE, RATE로 바꿀 수 있다.
set -euo pipefail
VID=$1; LINES=$2; O=$3; BG=${4:-0d1117}; VOICE=${VOICE:-"Yuna (Enhanced)"}; RATE=${RATE:-180}
mkdir -p "$O/tts"; D=$(mktemp -d); mkdir -p "$D/out"; rm -rf "$D/out/tts"; ln -s "$(cd "$O" && pwd)/tts" "$D/out/tts"
cp "$VID" "$D/video.mp4"
LEN=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$D/video.mp4")
grep -v '^#' "$LINES" | grep -v '^\s*$' > "$D/out/raw.tsv"
i=0
while IFS=$'\t' read -r cut id text; do
  if command -v say >/dev/null; then say -v "$VOICE" -r "$RATE" -o "$D/out/tts/$i.aiff" "$text"
  else n=$(echo -n "$text" | sed 's/\[\[[^]]*\]\]//g' | wc -m); ffmpeg -loglevel error -y -f lavfi -i "sine=d=$(python3 -c "print($n/7)")" "$D/out/tts/$i.aiff"; fi
  ffprobe -v error -show_entries format=duration -of csv=p=0 "$D/out/tts/$i.aiff" > "$D/out/tts/$i.dur"
  i=$((i+1))
done < "$D/out/raw.tsv"
python3 - "$D" "$LEN" "$BG" <<'PY'
import sys,subprocess
D,LEN,BG=sys.argv[1],float(sys.argv[2]),sys.argv[3]
rows=[l.rstrip('\n').split('\t') for l in open(f'{D}/out/raw.tsv',encoding='utf-8')]
cuts=[float(r[0]) for r in rows]+[LEN]
LEAD,TAIL=0.5,0.8
f=[];labels=[];t=0.0;out=[]
for i,r in enumerate(rows):
    a,b=cuts[i],cuts[i+1]; seg=b-a
    dur=float(open(f'{D}/out/tts/{i}.dur').read())
    extra=max(0.0,LEAD+dur+TAIL-seg)
    if i==len(rows)-1: extra+=1.5
    f.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={extra:.3f}[s{i}]")
    labels.append(f"[s{i}]")
    out.append(f"{t+LEAD:.2f}\t{r[1]}\t{r[2]}")
    print(f"{r[1]:8} 구간 {seg:5.2f}s  내레이션 {dur:5.2f}s  정지 +{extra:4.2f}s  시작 {t+LEAD:6.2f}s")
    t+=seg+extra
f.append("".join(labels)+f"concat=n={len(rows)}:v=1:a=0,fps=30,scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x{BG},format=yuv420p[v]")
subprocess.run(['ffmpeg','-loglevel','error','-y','-i',f'{D}/video.mp4','-filter_complex',';'.join(f),'-map','[v]','-c:v','libx264','-crf','20','-movflags','+faststart',f'{D}/out/video_1080.mp4'],check=True)
open(f'{D}/out/lines.tsv','w',encoding='utf-8').write("# 시작초\tid\t문장 (build.sh가 video_1080.mp4 기준으로 맞춘 값)\n"+"\n".join(out)+"\n")
print(f"총 {t:.1f}s")
PY
mv "$D/out/video_1080.mp4" "$D/out/lines.tsv" "$O/"; rm -rf "$D"; echo "→ $O/video_1080.mp4, $O/lines.tsv"
