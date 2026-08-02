#!/bin/bash
# ---------------------------------------------------------------------------
# Transcritor de Audiências — ponto de entrada.
#
# Coloque os vídeos na pasta "entrada" e execute este arquivo.
# Ele prepara o ambiente sozinho na primeira vez e depois só transcreve.
# ---------------------------------------------------------------------------

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$RAIZ" || exit 1

VENV="$RAIZ/venv"
PY="$VENV/bin/python"

pausar_no_fim() {
    # Aberto por duplo-clique, a janela fecharia sozinha ao terminar; segura ela.
    if [ -n "${ABERTO_POR_ATALHO:-}" ] && [ -t 0 ]; then
        echo
        read -r -p "Pressione ENTER para fechar..."
    fi
}
trap pausar_no_fim EXIT

echo "======================================================================"
echo "  TRANSCRITOR DE AUDIÊNCIAS"
echo "======================================================================"

# --- ffmpeg ---------------------------------------------------------------
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo
    echo "[ERRO] O ffmpeg não está instalado."
    echo "       Ele é necessário para ler os vídeos. Instale com:"
    echo
    echo "           sudo apt install ffmpeg"
    echo
    exit 1
fi

# --- ambiente Python ------------------------------------------------------
if [ ! -x "$PY" ]; then
    echo
    echo "Primeira execução: preparando o ambiente (isso leva alguns minutos)."
    echo

    if ! command -v python3 >/dev/null 2>&1; then
        echo "[ERRO] Python 3 não encontrado. Instale com: sudo apt install python3 python3-venv"
        exit 1
    fi

    if ! python3 -m venv "$VENV"; then
        echo "[ERRO] Não consegui criar o ambiente virtual."
        echo "       Talvez falte o pacote: sudo apt install python3-venv"
        exit 1
    fi

    "$PY" -m pip install --upgrade pip || exit 1
    if ! "$PY" -m pip install -r "$RAIZ/requirements.txt"; then
        echo
        echo "[ERRO] Falha ao instalar as dependências. Verifique sua conexão."
        exit 1
    fi
    echo
    echo "Ambiente pronto."
fi

# --- dependências presentes? ----------------------------------------------
if ! "$PY" -c "import faster_whisper, pyannote.audio" >/dev/null 2>&1; then
    echo
    echo "Instalando dependências que faltam..."
    "$PY" -m pip install -r "$RAIZ/requirements.txt" || exit 1
fi

# --- transcrever ----------------------------------------------------------
# Sem 'exec': o shell precisa continuar vivo para o trap de pausa funcionar.
echo
"$PY" -u "$RAIZ/processar_pasta.py" "$@"
exit $?
