# Shared settings: everything lives in the Local AI folder
export LAI="$HOME/Local AI"
export OLLAMA_MODELS="$LAI/models"
export OLLAMA_MAX_LOADED_MODELS=3
export OLLAMA_NO_CLOUD=1
export OLLAMA_CONTEXT_LENGTH=8192
export OLLAMA_KEEP_ALIVE=10m
export OLLAMA_BASE_URL="http://127.0.0.1:11434"
export DATA_DIR="$LAI/data/webui"
export HF_HOME="$LAI/cache/huggingface"
export UV_CACHE_DIR="$LAI/cache/uv"
export WEBUI_AUTH=False
export ENABLE_OPENAI_API=False
export RAG_EMBEDDING_ENGINE=ollama
export RAG_EMBEDDING_MODEL=bge-m3
export DEFAULT_MODELS=auto_router.auto
export ANONYMIZED_TELEMETRY=False
export SCARF_NO_ANALYTICS=true
export DO_NOT_TRACK=true
export DEFAULT_LOCALE=$([ "$(cat "$LAI/app/lang.txt" 2>/dev/null)" = en ] && echo en-US || echo uk-UA)  # default UI language = app/lang.txt
export DEFAULT_PROMPT_SUGGESTIONS='[{"title":["What is in the photo?","attach a picture with +"],"content":"What is in this photo? Describe it in detail."},{"title":["Edit a photo","e.g. replace the background"],"content":"Replace the background of the photo with a seaside"},{"title":["Help with text","email, post, translation"],"content":"Help me write a polite email "},{"title":["Write code","Python, JS, Excel"],"content":"Write a Python script that "}]'
export WHISPER_MODEL=large-v3-turbo
export WHISPER_LANGUAGE=$([ "$(cat "$LAI/app/lang.txt" 2>/dev/null)" = en ] && echo en || echo uk)  # speech language = UI language (no auto-detect)
export WHISPER_INITIAL_PROMPT=$([ "$WHISPER_LANGUAGE" = en ] && echo "Hello. This is a conversation in English." || echo "Привіт. Це розмова українською мовою: відкрий Chrome, знайди на YouTube, намалюй, напиши лист.")
export WHISPER_VAD_FILTER=True
export ENABLE_VERSION_UPDATE_CHECK=False
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
