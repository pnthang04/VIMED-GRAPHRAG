#!/bin/bash
# kg <tk> <lệnh kaggle ...>: chạy Kaggle CLI bằng token của tài khoản <tk> (1 = phamngocthangkt1, 2 = thangkth), đọc từ .env.
# Không in token: mọi output lọc chuỗi KGAT_. Ví dụ: bash kg.sh 2 kernels status thangkth/ff-rtx-g
A=$1; shift
case $A in 1) KEY=KAGGLE_API_TOKEN;; 2) KEY=KAGGLE_API_TOKEN_2;; 3) KEY=KAGGLE_API_TOKEN_3;; 4) KEY=KAGGLE_API_TOKEN_4;; 5) KEY=KAGGLE_API_TOKEN_5;; 6) KEY=KAGGLE_API_TOKEN_6;; *) echo "tk phải là 1–6"; exit 2;; esac
export UV_CACHE_DIR="${UV_CACHE_DIR:-C:/Project/VIMED-GRAPHRAG/.uv-kaggle/cache}" UV_TOOL_DIR="${UV_TOOL_DIR:-C:/Project/VIMED-GRAPHRAG/.uv-kaggle/tools}"
export KAGGLE_API_TOKEN=$(grep -E "^$KEY=" ${KG_ENV:-C:/Project/VIMED-GRAPHRAG/.env} | tail -1 | cut -d= -f2-) PYTHONUTF8=1
[ -z "$KAGGLE_API_TOKEN" ] && { echo "thiếu $KEY trong .env"; exit 2; }
timeout ${KG_TIMEOUT:-600} uvx --quiet --with six kaggle "$@" 2>&1 | sed 's/KGAT_[A-Za-z0-9]*/<redacted>/g'
