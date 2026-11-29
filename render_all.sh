#!/bin/bash
# Re-render all five edits, each on its own generated track.
set -e
cd "$(dirname "$0")"
G=$(python3 -c "import re;print(re.search(r'GRADE = \"(.*)\"',open('speed_ramp_edit.py').read()).group(1))")
render() {  # name style clips...
  name=$1; style=$2; shift 2
  cuts=$(python3 -c "import json;print(','.join(map(str,json.load(open('audio/generated/$style.json'))['cuts'])))")
  end=$(python3 -c "import json;print(json.load(open('audio/generated/$style.json'))['end'])")
  python3 speed_ramp_edit.py "$@" -o output/$name.mp4 --cuts "$cuts" --end "$end" --audio audio/generated/$style.wav 2>&1 | tail -1
  ffmpeg -v error -y -i output/$name.mp4 -vf "$G" -c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p -c:a copy output/${name}_graded.mp4
}
C=clips;     render edit1_red_phonk       phonk     $C/C7923.MP4 $C/C7925.MP4 $C/C7929.MP4 $C/C7931.MP4 $C/C7921.MP4 &
C=clips_new; render edit2_white_house     house     $C/C7935.MP4 $C/C8032.MP4 $C/C7936.MP4 $C/C8033.MP4 $C/C8034.MP4 $C/C7934.MP4 &
C=clips_3;   render edit3_black_driftphonk driftphonk $C/C7959.MP4 $C/C7965.MP4 $C/C7960.MP4 $C/C7961.MP4 $C/C7967.MP4 $C/C7963.MP4 $C/C7968.MP4 $C/C7958.MP4 &
wait
C=clips_4;   render edit4_green_hardtechno hardtechno $C/C7946.MP4 $C/C7950.MP4 $C/C7947.MP4 $C/C7952.MP4 $C/C7948.MP4 $C/C7953.MP4 $C/C7954.MP4 $C/C7945.MP4 &
C=clips_5;   render edit5_blue_cinematic  cinematic $C/C7991.MP4 $C/C8002.MP4 $C/C7992.MP4 $C/C7994.MP4 $C/C8000.MP4 $C/C8007.MP4 $C/C7993.MP4 $C/C7995.MP4 $C/C8004.MP4 $C/C7998.MP4 $C/C7996.MP4 $C/C7989.MP4 &
wait
