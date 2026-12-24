#!/bin/bash
# kwatch <tk> <owner/notebook> [...]: in đổi trạng thái mỗi 3 phút, thoát khi mọi notebook COMPLETE/ERROR/CANCEL; 3 lần gọi lỗi liên tiếp → GOI_LOI.
# Chạy nền, ghi log; Monitor lọc "QUEUED|RUNNING|COMPLETE|ERROR|CANCEL|GOI_LOI|TAT_CA_XONG".
D=$(dirname "$0"); A=$1; shift
declare -A last fail
while :; do
  left=0
  for k in "$@"; do
    s=$(KG_TIMEOUT=180 bash $D/kg.sh $A kernels status $k | tail -1 | grep -oE 'QUEUED|RUNNING|COMPLETE|ERROR|CANCEL[A-Z_]*')
    if [ -z "$s" ]; then fail[$k]=$(( ${fail[$k]:-0} + 1 )); [ ${fail[$k]} -ge 3 ] && echo "$(date +%H:%M) $k GOI_LOI"; left=1; continue; fi
    fail[$k]=0; [ "$s" != "${last[$k]}" ] && echo "$(date +%H:%M) $k $s"; last[$k]=$s
    case $s in QUEUED|RUNNING) left=1;; esac
  done
  [ $left = 0 ] && { echo "TAT_CA_XONG"; exit 0; }
  sleep 180
done
