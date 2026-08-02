#!/usr/bin/env python3
"""
Pipeline de transcrição de audiência judicial com diarização.

Fluxo:
  1. Extrai áudio do vídeo (ffmpeg -> WAV mono 16kHz)
  2. Transcreve com faster-whisper (large-v3, PT-BR)
  3. Identifica locutores com pyannote.audio (diarization-3.1)
  4. Mescla transcrição + locutores e salva em .txt, .srt e .json

Uso:
  python transcrever_audiencia.py                    # usa VIDEO_PADRAO abaixo
  python transcrever_audiencia.py outro_video.mp4    # sobrescreve pela linha de comando

Pré-requisitos:
  - ffmpeg instalado no sistema
  - Token do HuggingFace com acesso a pyannote/speaker-diarization-3.1
    (aceite os termos em https://huggingface.co/pyannote/speaker-diarization-3.1)
    O token só é necessário no primeiro download; depois o modelo fica em
    ~/.cache/huggingface/ e o script roda sem token.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

# ---------------------------------------------------------------------------
# >>> ENDEREÇO DO VÍDEO A TRANSCREVER <<<
# Troque aqui o nome/caminho do vídeo. Pode ser um caminho absoluto
# (ex.: Path("/home/usuario/videos/audiencia.mp4")) ou apenas o nome do
# arquivo, que será procurado nesta mesma pasta.
# Passar o vídeo na linha de comando tem prioridade sobre este valor.
# ---------------------------------------------------------------------------

VIDEO_PADRAO = Path(__file__).resolve().parent / "audiencia.mp4"

# Nº de locutores esperado (None = detecção automática pelo pyannote).
# Se você souber quantas pessoas falam na gravação, informe aqui: a separação
# das vozes melhora bastante.
NUM_LOCUTORES_PADRAO: int | None = None

# ---------------------------------------------------------------------------
# Nomes reais dos locutores.
#
# O pyannote não sabe quem é quem — ele só separa as vozes em SPEAKER_00,
# SPEAKER_01, ... Depois de gerar o .txt, abra-o, identifique cada voz pelo
# conteúdo da fala e preencha o dicionário abaixo. Em seguida rode:
#
#     python transcrever_audiencia.py --renomear
#
# Isso reescreve .txt/.srt/.json a partir do .json já existente, sem
# retranscrever nem rediarizar (questão de segundos).
# ---------------------------------------------------------------------------

NOMES_LOCUTORES: dict[str, str] = {
    # "SPEAKER_00": "Juiz",
    # "SPEAKER_01": "Advogado da parte autora",
    # "SPEAKER_02": "Advogado da parte requerida",
    # "SPEAKER_03": "1ª testemunha",
    # "SPEAKER_04": "2ª testemunha",
}

# ---------------------------------------------------------------------------
# Estruturas de dados
# ---------------------------------------------------------------------------


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str
    speaker: str = "DESCONHECIDO"   # nome exibido (real, se mapeado)
    speaker_id: str = ""            # rótulo bruto do pyannote (SPEAKER_XX)


# ---------------------------------------------------------------------------
# Etapa 1 — extração de áudio
# ---------------------------------------------------------------------------


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """Extrai áudio mono 16kHz WAV (formato ideal pro Whisper e pyannote)."""
    if audio_path.exists() and audio_path.stat().st_mtime >= video_path.stat().st_mtime:
        print(f"       áudio já existe, reaproveitando ({audio_path.stat().st_size / 1e6:.0f} MB)")
        return

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn",                    # sem vídeo
        "-ac", "1",               # mono
        "-ar", "16000",           # 16 kHz
        "-c:a", "pcm_s16le",      # WAV sem compressão
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        # O ffmpeg despeja um banner enorme antes do erro real; fica só o fim.
        linhas = [l for l in result.stderr.splitlines() if l.strip()]
        motivo = "\n".join(linhas[-4:]) if linhas else "motivo não informado"
        audio_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"o ffmpeg não conseguiu ler '{video_path.name}'. "
            f"O arquivo pode estar corrompido ou não ser áudio/vídeo.\n{motivo}"
        )


# ---------------------------------------------------------------------------
# Etapa 2 — transcrição (faster-whisper)
# ---------------------------------------------------------------------------


LEGAL_PROMPT = (
    "Audiência judicial no Brasil. Meritíssimo, Excelência, advogado, "
    "advogada, réu, ré, autor, autora, testemunha, depoente, preliminar, "
    "tutela antecipada, contestação, sentença, juiz, juíza, promotor, "
    "ministério público, acusação, defesa, depoimento pessoal, oitiva."
)


def transcribe(
    audio_path: Path,
    model_size: str = "large-v3-turbo",
    device: str = "cpu",
    compute_type: str = "int8",
    threads: int = 0,
    condition_on_previous_text: bool = False,
    language: str = "pt",
) -> list[TranscriptSegment]:
    """Transcreve o áudio e retorna segmentos com timestamps."""
    from faster_whisper import WhisperModel

    print(f"       carregando modelo {model_size} ({device}, {compute_type}, threads={threads or 'auto'})...")
    model = WhisperModel(
        model_size, device=device, compute_type=compute_type, cpu_threads=threads
    )

    segments_iter, info = model.transcribe(
        str(audio_path),
        language=language,
        vad_filter=True,                 # remove silêncios longos
        vad_parameters={"min_silence_duration_ms": 500},
        initial_prompt=LEGAL_PROMPT,     # viés pra terminologia jurídica
        beam_size=5,
        # Em gravações longas, encadear o texto anterior favorece loops de
        # repetição/alucinação. Por padrão desligado (ver --condition-on-previous).
        condition_on_previous_text=condition_on_previous_text,
    )
    print(f"       idioma detectado: {info.language} (prob {info.language_probability:.2f})")
    total = info.duration or 0.0
    print(f"       duração do áudio: {format_ts(total)}")

    segments: list[TranscriptSegment] = []
    started = time.monotonic()
    last_report = 0.0
    for seg in segments_iter:
        segments.append(TranscriptSegment(
            start=seg.start,
            end=seg.end,
            text=seg.text.strip(),
        ))
        # progresso a cada ~60s de áudio processado (o processo é longo em CPU)
        if total and seg.end - last_report >= 60:
            last_report = seg.end
            elapsed = time.monotonic() - started
            pct = seg.end / total * 100
            eta = elapsed / seg.end * (total - seg.end) if seg.end else 0
            print(f"       {pct:5.1f}%  ({format_ts(seg.end)}/{format_ts(total)})"
                  f"  decorrido {format_ts(elapsed)}  restante ~{format_ts(eta)}",
                  flush=True)
    return segments


# ---------------------------------------------------------------------------
# Etapa 3 — diarização (pyannote)
# ---------------------------------------------------------------------------


def diarize(
    audio_path: Path,
    hf_token: str | None = None,
    device: str = "cpu",
    num_speakers: int | None = None,
) -> list[tuple[float, float, str]]:
    """
    Identifica trechos por locutor.
    Retorna lista de (start, end, speaker_label) ordenada por tempo.

    `hf_token` é opcional: se o modelo já estiver no cache local do
    HuggingFace, o carregamento funciona sem autenticação.
    """
    import torch
    from pyannote.audio import Pipeline
    from pyannote.audio.pipelines.utils.hook import ProgressHook

    pipeline = Pipeline.from_pretrained(
        "pyannote/speaker-diarization-3.1",
        token=hf_token,
    )
    if pipeline is None:
        raise RuntimeError(
            "Falha ao carregar pyannote. Verifique o token HF e se você "
            "aceitou os termos em huggingface.co/pyannote/speaker-diarization-3.1"
        )

    if device == "cuda" and torch.cuda.is_available():
        pipeline.to(torch.device("cuda"))

    kwargs = {}
    if num_speakers is not None:
        kwargs["num_speakers"] = num_speakers

    with ProgressHook() as hook:
        diarization = pipeline(str(audio_path), hook=hook, **kwargs)

    # pyannote 4.x returns DiarizeOutput; 3.x returned Annotation directly
    annotation = getattr(diarization, "speaker_diarization", diarization)

    turns: list[tuple[float, float, str]] = []
    for turn, _, speaker in annotation.itertracks(yield_label=True):
        turns.append((turn.start, turn.end, speaker))
    turns.sort(key=lambda t: t[0])
    return turns


# ---------------------------------------------------------------------------
# Etapa 4 — mescla transcrição + locutores
# ---------------------------------------------------------------------------


def assign_speakers(
    segments: list[TranscriptSegment],
    turns: list[tuple[float, float, str]],
) -> list[TranscriptSegment]:
    """Para cada segmento da transcrição, atribui o locutor com maior sobreposição."""
    for seg in segments:
        best_speaker = "DESCONHECIDO"
        best_overlap = 0.0
        for t_start, t_end, speaker in turns:
            if t_end < seg.start:
                continue
            if t_start > seg.end:
                break
            overlap = max(0.0, min(seg.end, t_end) - max(seg.start, t_start))
            if overlap > best_overlap:
                best_overlap = overlap
                best_speaker = speaker
        seg.speaker_id = best_speaker
        seg.speaker = best_speaker
    return segments


def apply_names(
    segments: list[TranscriptSegment],
    nomes: dict[str, str] | None = None,
) -> list[TranscriptSegment]:
    """
    Substitui SPEAKER_XX pelos nomes reais.

    Usa `nomes` se informado; caso contrário, o NOMES_LOCUTORES do módulo.
    """
    mapa = NOMES_LOCUTORES if nomes is None else nomes
    for seg in segments:
        raw = seg.speaker_id or seg.speaker
        seg.speaker_id = raw
        seg.speaker = mapa.get(raw, raw)
    return segments


# ---------------------------------------------------------------------------
# Formatação de saída
# ---------------------------------------------------------------------------


def format_ts(seconds: float, *, srt: bool = False) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if srt:
        return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")
    return f"{h:02d}:{m:02d}:{int(s):02d}"


def save_txt(segments: Iterable[TranscriptSegment], path: Path) -> None:
    """Saída legível: agrupa falas consecutivas do mesmo locutor."""
    with path.open("w", encoding="utf-8") as f:
        current_speaker = None
        buffer: list[str] = []
        block_start: float | None = None

        def flush() -> None:
            if buffer and current_speaker is not None and block_start is not None:
                f.write(f"\n[{format_ts(block_start)}] {current_speaker}:\n")
                f.write(" ".join(buffer).strip() + "\n")

        for seg in segments:
            if seg.speaker != current_speaker:
                flush()
                buffer = [seg.text]
                current_speaker = seg.speaker
                block_start = seg.start
            else:
                buffer.append(seg.text)
        flush()


def save_srt(segments: Iterable[TranscriptSegment], path: Path) -> None:
    """Legenda SRT (útil pra reproduzir o vídeo com legenda)."""
    with path.open("w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, 1):
            f.write(f"{i}\n")
            f.write(f"{format_ts(seg.start, srt=True)} --> {format_ts(seg.end, srt=True)}\n")
            f.write(f"{seg.speaker}: {seg.text}\n\n")


def save_json(segments: Iterable[TranscriptSegment], path: Path) -> None:
    data = [asdict(s) for s in segments]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_all(segments: list[TranscriptSegment], base: Path) -> tuple[Path, Path, Path]:
    txt_path, srt_path, json_path = (
        base.with_suffix(".txt"), base.with_suffix(".srt"), base.with_suffix(".json")
    )
    save_txt(segments, txt_path)
    save_srt(segments, srt_path)
    save_json(segments, json_path)
    return txt_path, srt_path, json_path


def relabel(video: Path, output_dir: Path | None) -> None:
    """Reaplica NOMES_LOCUTORES ao .json já gerado e reescreve as saídas."""
    base = (output_dir or video.parent) / video.stem
    json_path = base.with_suffix(".json")
    if not json_path.exists():
        print(f"[ERRO] Não encontrei {json_path}. Rode a transcrição primeiro.",
              file=sys.stderr)
        sys.exit(1)

    data = json.loads(json_path.read_text(encoding="utf-8"))
    segments = [TranscriptSegment(**s) for s in data]
    apply_names(segments)

    usados = sorted({s.speaker_id for s in segments})
    sem_nome = [s for s in usados if s not in NOMES_LOCUTORES]
    txt_path, srt_path, _ = save_all(segments, base)

    print(f"Locutores no arquivo: {usados}")
    if sem_nome:
        print(f"[AVISO] Ainda sem nome em NOMES_LOCUTORES: {sem_nome}")
    print(f"✓ Saídas reescritas:\n  - {txt_path}\n  - {srt_path}\n  - {json_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Transcrição de audiência judicial com diarização (Whisper + pyannote)."
    )
    parser.add_argument("video", type=Path, nargs="?", default=VIDEO_PADRAO,
                        help=f"Caminho do vídeo de entrada (default: {VIDEO_PADRAO.name})")
    parser.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"),
                        help="Token HuggingFace (só necessário no 1º download do pyannote; "
                             "também lido da variável de ambiente HF_TOKEN)")
    parser.add_argument("--model", default="large-v3-turbo",
                        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3", "large-v3-turbo"],
                        help="Tamanho do modelo Whisper (default: large-v3-turbo)")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"],
                        help="Dispositivo para inferência (default: cpu)")
    parser.add_argument("--compute-type", default="int8",
                        choices=["int8", "int8_float16", "float16", "float32"],
                        help="Precisão (int8 é ótimo pra CPU, float16 pra GPU)")
    parser.add_argument("--threads", type=int, default=0,
                        help="Nº de threads de CPU para o Whisper (0 = todos os núcleos)")
    parser.add_argument("--condition-on-previous", action="store_true",
                        help="Encadeia o texto anterior no Whisper (melhor coesão, "
                             "porém com risco de loops de repetição em áudios longos)")
    parser.add_argument("--num-speakers", type=int, default=NUM_LOCUTORES_PADRAO,
                        help="Nº fixo de locutores (se souber, melhora a diarização)")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="Diretório de saída (default: mesmo do vídeo)")
    parser.add_argument("--keep-audio", action="store_true",
                        help="Não apagar o .wav intermediário")
    parser.add_argument("--renomear", action="store_true",
                        help="Apenas reaplica NOMES_LOCUTORES ao .json já gerado e "
                             "reescreve .txt/.srt/.json (não transcreve nem diariza)")
    args = parser.parse_args()

    if args.renomear:
        relabel(args.video, args.output_dir)
        return

    if not args.video.exists():
        print(f"[ERRO] Vídeo não encontrado: {args.video}", file=sys.stderr)
        sys.exit(1)

    print(f"Vídeo: {args.video}  ({args.video.stat().st_size / 1e6:.0f} MB)")

    out_dir = args.output_dir or args.video.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / args.video.stem
    audio_path = base.with_suffix(".wav")

    transcript_cache = base.with_suffix(".transcript_cache.json")

    print(f"[1/4] Extraindo áudio -> {audio_path}")
    try:
        extract_audio(args.video, audio_path)
    except RuntimeError as erro:
        print(f"[ERRO] {erro}", file=sys.stderr)
        sys.exit(1)

    if transcript_cache.exists():
        print(f"[2/4] Carregando transcrição do cache -> {transcript_cache}")
        data = json.loads(transcript_cache.read_text(encoding="utf-8"))
        segments = [TranscriptSegment(**s) for s in data]
        print(f"       {len(segments)} segmentos carregados do cache")
    else:
        print(f"[2/4] Transcrevendo com Whisper {args.model}")
        segments = transcribe(
            audio_path,
            model_size=args.model,
            device=args.device,
            compute_type=args.compute_type,
            threads=args.threads,
            condition_on_previous_text=args.condition_on_previous,
        )
        print(f"       {len(segments)} segmentos transcritos")
        transcript_cache.write_text(
            json.dumps([asdict(s) for s in segments], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"       cache salvo -> {transcript_cache}")

    print(f"[3/4] Diarizando com pyannote/speaker-diarization-3.1")
    turns = diarize(
        audio_path,
        hf_token=args.hf_token,
        device=args.device,
        num_speakers=args.num_speakers,
    )
    speakers = sorted({s for _, _, s in turns})
    print(f"       {len(speakers)} locutores detectados: {speakers}")

    print(f"[4/4] Mesclando e salvando saídas")
    segments = assign_speakers(segments, turns)
    apply_names(segments)
    if NOMES_LOCUTORES:
        faltando = [s for s in speakers if s not in NOMES_LOCUTORES]
        if faltando:
            print(f"       [aviso] sem nome em NOMES_LOCUTORES: {faltando}")

    txt_path, srt_path, json_path = save_all(segments, base)

    if not args.keep_audio:
        audio_path.unlink(missing_ok=True)
    transcript_cache.unlink(missing_ok=True)

    print("\n✓ Concluído!")
    print(f"  - Texto legível : {txt_path}")
    print(f"  - Legenda SRT   : {srt_path}")
    print(f"  - JSON (dados)  : {json_path}")
    if not NOMES_LOCUTORES:
        print("\nPara trocar SPEAKER_XX pelos nomes reais: identifique cada voz no "
              ".txt, preencha NOMES_LOCUTORES no topo do script e rode "
              "'python transcrever_audiencia.py --renomear'.")


if __name__ == "__main__":
    main()
