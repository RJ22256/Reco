#!/data/data/com.termux/files/usr/bin/bash
# streamrec setup for Android (Termux). Run once:  bash setup_android.sh
set -e
echo "== Installing Python, ffmpeg and yt-dlp =="
pkg update -y
pkg install -y python ffmpeg
pip install -U yt-dlp

echo "== Allow access to phone storage (tap Allow) =="
termux-setup-storage || true
sleep 3

mkdir -p ~/streamrec
cp -n streamrec.py channels.txt ~/streamrec/ 2>/dev/null || true

# Short command: type 'rec' to start recording
cat > "$PREFIX/bin/rec" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
cd ~/streamrec
termux-wake-lock 2>/dev/null   # keep running with the screen off
python streamrec.py -o ~/storage/downloads/streamrec "$@"
termux-wake-unlock 2>/dev/null
EOF
chmod +x "$PREFIX/bin/rec"

echo
echo "Done! Edit your channels with:  nano ~/streamrec/channels.txt"
echo "Start recording with:           rec"
echo "Videos are saved to your phone's Downloads/streamrec folder."
