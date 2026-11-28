#!/data/data/com.termux/files/usr/bin/bash
# Local Coder installer for Android (Termux), e.g. Pixel 9.
# Builds llama.cpp (llama-server), downloads a GGUF model, installs app.py and
# writes ~/start_local_coder.sh. Run from the cloned repo:
#   bash local-coder/termux/install_termux.sh
# Override the model with: MODEL_URL=https://.../model.gguf bash install_termux.sh
set -e

APP="$HOME/LocalCoder"
LLAMA_DIR="$HOME/llama.cpp"
MODEL_URL="${MODEL_URL:-https://huggingface.co/bartowski/Qwen2.5-Coder-3B-Instruct-abliterated-GGUF/resolve/main/Qwen2.5-Coder-3B-Instruct-abliterated-Q4_K_M.gguf}"
MODEL_FILE="$HOME/models/$(basename "$MODEL_URL")"
SRC="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== 1/5 Installing Termux packages ==="
pkg update -y
pkg install -y python git cmake clang make curl

echo "=== 2/5 Building llama-server (this takes a while on a phone) ==="
if [ ! -d "$LLAMA_DIR" ]; then
  git clone --depth 1 https://github.com/ggml-org/llama.cpp "$LLAMA_DIR"
fi
cmake -S "$LLAMA_DIR" -B "$LLAMA_DIR/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF
cmake --build "$LLAMA_DIR/build" --config Release -j 4 --target llama-server

echo "=== 3/5 Downloading model ==="
mkdir -p "$HOME/models"
curl -L --fail -C - -o "$MODEL_FILE" "$MODEL_URL"

echo "=== 4/5 Installing app ==="
mkdir -p "$APP"
cp "$SRC/app.py" "$APP/app.py"
cat > "$HOME/start_local_coder.sh" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
"$LLAMA_DIR/build/bin/llama-server" -m "$MODEL_FILE" -c 4096 --host 127.0.0.1 --port 8080 --jinja &
SERVER_PID=\$!
trap 'kill \$SERVER_PID 2>/dev/null' EXIT
until curl -s http://127.0.0.1:8080/health >/dev/null; do sleep 1; done
cd "$APP"
LOCAL_CODER_BACKEND=llamacpp LOCAL_CODER_URL=http://127.0.0.1:8080 python app.py
EOF
chmod +x "$HOME/start_local_coder.sh"

echo "=== 5/5 Starting Local Coder ==="
echo "Open http://127.0.0.1:8765 in Chrome on this phone."
"$HOME/start_local_coder.sh"
