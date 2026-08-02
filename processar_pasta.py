#!/usr/bin/env python3
"""
Transcritor de Audiências — processamento em lote por pasta.

Uso normal: coloque os vídeos na pasta "entrada" e execute ./transcrever.sh
(ou dê duplo-clique no atalho). Este arquivo não precisa ser editado — os
ajustes ficam todos no config.ini.

O que ele faz, para cada vídeo encontrado:
  1. extrai o áudio;
  2. transcreve a fala;
  3. separa as vozes (quem falou quando);
  4. grava saida/<nome do vídeo>/ com .txt, .srt, .json, log e um arquivo
     locutores.ini para você dar nome a cada voz.

Rodar de novo depois de preencher o locutores.ini reescreve as saídas com os
nomes reais, sem reprocessar o vídeo.
"""

from __future__ import annotations

import configparser
import json
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import transcrever_audiencia as motor

RAIZ = Path(__file__).resolve().parent

EXTENSOES_VIDEO = {
    ".mp4", ".mkv", ".avi", ".mov", ".m4v", ".webm", ".mpg", ".mpeg",
    ".wmv", ".flv", ".ts", ".3gp", ".ogv",
}
EXTENSOES_AUDIO = {
    ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wma",
}
EXTENSOES = EXTENSOES_VIDEO | EXTENSOES_AUDIO

PADROES = {
    "modelo": "large-v3-turbo",
    "dispositivo": "cpu",
    "precisao": "int8",
    "threads": "0",
    "idioma": "pt",
    "num_locutores": "0",
    "hf_token": "",
    "entrada": "entrada",
    "saida": "saida",
    "processados": "processados",
    "mover_apos_processar": "sim",
    "manter_wav": "nao",
    "notificar": "sim",
}


# ---------------------------------------------------------------------------
# Infraestrutura: log, configuração, notificação
# ---------------------------------------------------------------------------


class Registro:
    """Escreve na tela e num arquivo de log ao mesmo tempo."""

    def __init__(self) -> None:
        self.arquivo = None

    def abrir(self, caminho: Path) -> None:
        self.fechar()
        self.arquivo = caminho.open("a", encoding="utf-8")

    def fechar(self) -> None:
        if self.arquivo:
            self.arquivo.close()
            self.arquivo = None

    def write(self, texto: str) -> int:
        sys.__stdout__.write(texto)
        sys.__stdout__.flush()
        if self.arquivo:
            self.arquivo.write(texto)
            self.arquivo.flush()
        return len(texto)

    def flush(self) -> None:
        sys.__stdout__.flush()
        if self.arquivo:
            self.arquivo.flush()


def ler_config(caminho: Path) -> dict[str, str]:
    """Lê o config.ini achatando todas as seções, com queda para os padrões."""
    valores = dict(PADROES)
    if not caminho.exists():
        return valores

    parser = configparser.ConfigParser(inline_comment_prefixes=(";",))
    try:
        parser.read(caminho, encoding="utf-8")
    except configparser.Error as erro:
        print(f"[aviso] config.ini com problema ({erro}); usando os valores padrão.")
        return valores

    for secao in parser.sections():
        for chave, valor in parser.items(secao):
            if chave in valores:
                valores[chave] = valor.strip()
    return valores


def sim(valor: str) -> bool:
    return valor.strip().lower() in {"sim", "s", "true", "1", "yes", "y"}


def inteiro(valor: str, padrao: int = 0) -> int:
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return padrao


def notificar(titulo: str, corpo: str, ativo: bool, urgencia: str = "normal") -> None:
    """Notificação de sistema + bipe. Nunca interrompe o programa se falhar."""
    if not ativo:
        return
    try:
        sys.__stdout__.write("\a")
        sys.__stdout__.flush()
        if shutil.which("notify-send"):
            subprocess.run(
                ["notify-send", "-a", "Transcritor de Audiências",
                 "-u", urgencia, titulo, corpo],
                check=False, capture_output=True, timeout=10,
            )
    except Exception:
        pass


def dur(segundos: float) -> str:
    segundos = max(0, int(segundos))
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def duracao_midia(caminho: Path) -> float:
    """Duração em segundos via ffprobe; 0 se não conseguir."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(caminho)],
            capture_output=True, text=True, timeout=60,
        )
        return float(r.stdout.strip())
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# Nomes dos locutores (arquivo locutores.ini de cada vídeo)
# ---------------------------------------------------------------------------


def estatisticas(segmentos) -> dict[str, dict]:
    """Tempo de fala, nº de falas, 1ª aparição e uma frase de amostra."""
    dados: dict[str, dict] = {}
    for s in segmentos:
        rot = s.speaker_id or s.speaker
        d = dados.setdefault(rot, {"tempo": 0.0, "falas": 0, "inicio": s.start,
                                   "amostra": ""})
        d["tempo"] += s.end - s.start
        d["falas"] += 1
        d["inicio"] = min(d["inicio"], s.start)
        texto = s.text.strip()
        if len(texto) > len(d["amostra"]) and len(texto) <= 160:
            d["amostra"] = texto
    return dict(sorted(dados.items(), key=lambda kv: -kv[1]["tempo"]))


def escrever_locutores_ini(caminho: Path, stats: dict[str, dict]) -> None:
    """Cria o modelo que o usuário preenche com os nomes reais."""
    linhas = [
        "; ---------------------------------------------------------------",
        "; QUEM É QUEM",
        ";",
        "; O programa separa as vozes, mas não sabe de quem elas são.",
        "; Abra o arquivo .txt desta mesma pasta, descubra quem é cada voz",
        "; pelo conteúdo da fala e escreva o nome ao lado do rótulo abaixo.",
        ";",
        "; Depois é só rodar o transcritor de novo: ele reescreve o .txt, o",
        "; .srt e o .json com os nomes, em segundos, sem reprocessar o vídeo.",
        ";",
        "; Exemplo:  SPEAKER_00 = Juiz",
        "; ---------------------------------------------------------------",
        "",
        "[locutores]",
    ]
    for rot, d in stats.items():
        if rot == "DESCONHECIDO":
            continue
        amostra = d["amostra"][:110].replace("\n", " ")
        linhas.append(
            f"; {dur(d['tempo'])} de fala, {d['falas']} trechos, "
            f"aparece primeiro em {motor.format_ts(d['inicio'])}"
        )
        if amostra:
            linhas.append(f';   exemplo: "{amostra}"')
        linhas.append(f"{rot} = ")
        linhas.append("")
    caminho.write_text("\n".join(linhas), encoding="utf-8")


def ler_locutores_ini(caminho: Path) -> dict[str, str]:
    """Devolve só os rótulos que receberam nome."""
    if not caminho.exists():
        return {}
    parser = configparser.ConfigParser(inline_comment_prefixes=(";",))
    parser.optionxform = str          # preserva SPEAKER_00 em maiúsculas
    try:
        parser.read(caminho, encoding="utf-8")
    except configparser.Error:
        return {}
    if not parser.has_section("locutores"):
        return {}
    return {k: v.strip() for k, v in parser.items("locutores") if v.strip()}


# ---------------------------------------------------------------------------
# Cabeçalho explicativo do .txt
# ---------------------------------------------------------------------------


def cabecalho(nome_origem: str, segmentos, nomes: dict[str, str],
              cfg: dict[str, str], duracao: float) -> str:
    stats = estatisticas(segmentos)
    falado = sum(d["tempo"] for d in stats.values())
    linha = "=" * 78

    p = [
        linha,
        "TRANSCRIÇÃO AUTOMÁTICA COM SEPARAÇÃO DE LOCUTORES",
        f"Arquivo de origem : {nome_origem}",
        f"Duração           : {dur(duracao)} — {len(segmentos)} trechos de fala",
        f"Gerado em         : {datetime.now():%d/%m/%Y às %H:%M}",
        f"  Transcrição     : faster-whisper {cfg['modelo']} "
        f"({cfg['idioma']}, {cfg['dispositivo']}, {cfg['precisao']})",
        f"  Separação vozes : pyannote/speaker-diarization-3.1"
        + (f", {cfg['num_locutores']} locutores fixos"
           if inteiro(cfg["num_locutores"]) > 0 else ", nº automático"),
        linha,
        "",
        "AVISO: documento gerado por computador, SEM revisão humana. Pode conter",
        "erros de transcrição e de atribuição de falas. Não substitui o termo",
        "oficial. Confira contra o áudio antes de qualquer uso processual.",
        "",
        "-" * 78,
        "LOCUTORES",
        "-" * 78,
        "",
    ]

    if nomes:
        p.append("Nomes aplicados a partir do arquivo locutores.ini:")
    else:
        p += [
            "As vozes foram separadas mas ainda não têm nome. Para dar nome a",
            "elas, preencha o arquivo locutores.ini desta pasta e rode o",
            "transcritor de novo.",
        ]
    p.append("")

    for rot, d in stats.items():
        nome = nomes.get(rot)
        etiqueta = f"{rot}  ->  {nome}" if nome else rot
        pct = d["tempo"] / falado * 100 if falado else 0
        p.append(f"  {etiqueta}")
        p.append(f"      {dur(d['tempo'])} de fala ({pct:.1f}%), {d['falas']} trechos, "
                 f"desde {motor.format_ts(d['inicio'])}")
    p += [
        "",
        "-" * 78,
        "COMO LER",
        "-" * 78,
        "",
        "A separação de vozes é estatística, não infalível. Ela costuma errar",
        "quando alguém participa por telefone ou link remoto, porque a qualidade",
        "do áudio muda a assinatura da voz — nesses casos duas pessoas podem cair",
        "no mesmo rótulo. Em trechos assim, guie-se pelo padrão pergunta/resposta",
        "e pelo conteúdo, não pelo rótulo.",
        "",
        "Nomes próprios são a parte mais frágil da transcrição: confira sempre a",
        "grafia de nomes de pessoas, lugares e números de processo.",
        "",
        "ATENÇÃO: este cabeçalho é regerado toda vez que o programa roda.",
        "Anotações feitas aqui serão perdidas.",
        "",
        linha,
        "TRANSCRIÇÃO",
        linha,
    ]
    return "\n".join(p) + "\n"


# ---------------------------------------------------------------------------
# Processamento de um vídeo
# ---------------------------------------------------------------------------


def gravar_saidas(segmentos, base: Path, nome_origem: str, nomes: dict[str, str],
                  cfg: dict[str, str], duracao: float) -> None:
    motor.save_srt(segmentos, base.with_suffix(".srt"))
    motor.save_json(segmentos, base.with_suffix(".json"))

    txt = base.with_suffix(".txt")
    motor.save_txt(segmentos, txt)
    txt.write_text(
        cabecalho(nome_origem, segmentos, nomes, cfg, duracao)
        + txt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def localizar_origem(stem: str, pastas) -> Path | None:
    """Procura o arquivo original, que pode já ter ido para 'processados'."""
    for pasta in pastas:
        for ext in EXTENSOES:
            candidato = pasta / f"{stem}{ext}"
            if candidato.exists():
                return candidato
    return None


def renomear(destino: Path, cfg: dict[str, str], origem: Path | None) -> bool:
    """
    Reaplica os nomes do locutores.ini às saídas já existentes.
    Devolve True se algo mudou. Não depende do vídeo original estar presente.
    """
    stem = destino.name
    base = destino / stem
    json_path = base.with_suffix(".json")
    if not json_path.exists():
        return False

    dados = json.loads(json_path.read_text(encoding="utf-8"))
    segmentos = [motor.TranscriptSegment(**s) for s in dados]
    if not segmentos:
        return False
    nomes = ler_locutores_ini(destino / "locutores.ini")

    atuais = {s.speaker_id or s.speaker: s.speaker for s in segmentos}
    desejados = {rot: nomes.get(rot, rot) for rot in atuais}
    if atuais == desejados:
        return False

    duracao = duracao_midia(origem) if origem else max(s.end for s in segmentos)
    motor.apply_names(segmentos, nomes)
    gravar_saidas(segmentos, base, origem.name if origem else stem,
                  nomes, cfg, duracao)
    aplicados = {k: v for k, v in nomes.items() if k in atuais}
    print(f"       {', '.join(f'{k} = {v}' for k, v in aplicados.items())}")
    return True


def processar(video: Path, destino: Path, cfg: dict[str, str], registro: Registro) -> str:
    """Devolve: 'transcrito', 'renomeado' ou 'em_dia'."""
    destino.mkdir(parents=True, exist_ok=True)
    registro.abrir(destino / "processamento.log")
    base = destino / video.stem
    ini = destino / "locutores.ini"

    print(f"\n{'=' * 70}")
    print(f"{video.name}   [{datetime.now():%d/%m/%Y %H:%M}]")
    print("=" * 70)

    # Já processado antes: só reaplica nomes, se houver o que aplicar.
    if base.with_suffix(".json").exists():
        if renomear(destino, cfg, video):
            print("✓ Saídas reescritas com os nomes do locutores.ini.")
            return "renomeado"
        print("Já estava transcrito e os nomes estão em dia — nada a fazer.")
        print("(Para refazer do zero, apague a pasta de saída deste vídeo.)")
        return "em_dia"

    duracao = duracao_midia(video)
    if duracao:
        print(f"Duração: {dur(duracao)}  |  estimativa: cerca de "
              f"{dur(duracao * 2.2)} de processamento nesta máquina")

    wav = base.with_suffix(".wav")
    cache = base.with_suffix(".cache.json")
    inicio = time.monotonic()

    print(f"\n[1/4] Extraindo o áudio")
    motor.extract_audio(video, wav)

    if cache.exists():
        print(f"[2/4] Aproveitando a transcrição já feita antes")
        segmentos = [motor.TranscriptSegment(**s)
                     for s in json.loads(cache.read_text(encoding="utf-8"))]
        print(f"       {len(segmentos)} trechos recuperados")
    else:
        print(f"[2/4] Transcrevendo a fala (etapa longa)")
        segmentos = motor.transcribe(
            wav,
            model_size=cfg["modelo"],
            device=cfg["dispositivo"],
            compute_type=cfg["precisao"],
            threads=inteiro(cfg["threads"]),
            language=cfg["idioma"],
        )
        print(f"       {len(segmentos)} trechos transcritos")
        cache.write_text(
            json.dumps([asdict(s) for s in segmentos], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    num = inteiro(cfg["num_locutores"])
    print(f"[3/4] Separando as vozes"
          f"{f' ({num} locutores)' if num > 0 else ' (nº automático)'}")
    turnos = motor.diarize(
        wav,
        hf_token=cfg["hf_token"] or None,
        device=cfg["dispositivo"],
        num_speakers=num if num > 0 else None,
    )
    vozes = sorted({v for _, _, v in turnos})
    print(f"       {len(vozes)} vozes distintas: {', '.join(vozes)}")

    print(f"[4/4] Montando os arquivos de saída")
    motor.assign_speakers(segmentos, turnos)
    nomes = ler_locutores_ini(ini)
    motor.apply_names(segmentos, nomes)
    gravar_saidas(segmentos, base, video.name, nomes, cfg, duracao)

    if not ini.exists():
        escrever_locutores_ini(ini, estatisticas(segmentos))

    cache.unlink(missing_ok=True)
    if not sim(cfg["manter_wav"]):
        wav.unlink(missing_ok=True)

    print(f"\n✓ Pronto em {dur(time.monotonic() - inicio)}")
    print(f"  {base.with_suffix('.txt').name}   texto para leitura")
    print(f"  {base.with_suffix('.srt').name}   legenda para o vídeo")
    print(f"  {base.with_suffix('.json').name}  dados estruturados")
    print(f"  locutores.ini    preencha os nomes e rode de novo")
    return "transcrito"


# ---------------------------------------------------------------------------
# Programa
# ---------------------------------------------------------------------------


def descartar_saida_vazia(destino: Path) -> None:
    """Remove a pasta de saída se o processamento falhou antes de gerar algo."""
    if not destino.is_dir():
        return
    if any(destino.glob("*.txt")) or any(destino.glob("*.json")):
        return
    try:
        shutil.rmtree(destino)
    except OSError:
        pass


def verificar_ffmpeg() -> bool:
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return True
    print("\n[ERRO] O ffmpeg não está instalado — ele é necessário para ler os vídeos.")
    print("       Instale com:  sudo apt install ffmpeg")
    return False


def main() -> int:
    registro = Registro()
    sys.stdout = registro

    cfg = ler_config(RAIZ / "config.ini")
    entrada = RAIZ / cfg["entrada"]
    saida = RAIZ / cfg["saida"]
    processados = RAIZ / cfg["processados"]
    for pasta in (entrada, saida, processados):
        pasta.mkdir(parents=True, exist_ok=True)

    notifica = sim(cfg["notificar"])

    print("=" * 70)
    print("  TRANSCRITOR DE AUDIÊNCIAS")
    print("=" * 70)
    print(f"Entrada: {entrada}")
    print(f"Saída  : {saida}")

    if not verificar_ffmpeg():
        return 1

    videos = sorted(p for p in entrada.iterdir()
                    if p.is_file() and p.suffix.lower() in EXTENSOES)

    inicio = time.monotonic()
    resultado: dict[str, list[str]] = {"transcrito": [], "renomeado": [],
                                       "em_dia": [], "erro": []}

    # Nomes de locutores preenchidos depois que o vídeo já saiu da entrada:
    # varre as saídas existentes e reescreve as que estiverem desatualizadas.
    pendentes_de_nome = [
        d for d in sorted(saida.iterdir())
        if d.is_dir()
        and (d / f"{d.name}.json").exists()
        and d.name not in {v.stem for v in videos}
    ]
    for destino in pendentes_de_nome:
        try:
            registro.abrir(destino / "processamento.log")
            if renomear(destino, cfg, localizar_origem(destino.name,
                                                       (entrada, processados))):
                print(f"\n[nomes] {destino.name}: saídas reescritas.")
                resultado["renomeado"].append(destino.name)
        except Exception:
            resultado["erro"].append(destino.name)
            print(f"\n[ERRO] Falha ao aplicar nomes em {destino.name}:")
            traceback.print_exc(file=registro)
        finally:
            registro.fechar()

    if not videos:
        if not resultado["renomeado"] and not resultado["erro"]:
            print(f"\nNenhum vídeo ou áudio na pasta de entrada.")
            print(f"Coloque os arquivos em:  {entrada}")
            print("Formatos aceitos: "
                  f"{', '.join(sorted(e.lstrip('.') for e in EXTENSOES))}")
            return 0
    else:
        print(f"\n{len(videos)} arquivo(s) na fila:")
        for v in videos:
            print(f"  - {v.name}  ({v.stat().st_size / 1e6:.0f} MB)")

    for i, video in enumerate(videos, 1):
        print(f"\n\n>>> {i} de {len(videos)}")
        destino = saida / video.stem
        try:
            estado = processar(video, destino, cfg, registro)
            resultado[estado].append(video.name)

            if estado == "transcrito" and sim(cfg["mover_apos_processar"]):
                destino_video = processados / video.name
                if destino_video.exists():
                    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
                    destino_video = processados / f"{video.stem}_{carimbo}{video.suffix}"
                shutil.move(str(video), str(destino_video))
                print(f"  vídeo movido para: {destino_video}")

        except KeyboardInterrupt:
            print("\n\n[interrompido pelo usuário]")
            print("O progresso da transcrição foi salvo — rodar de novo continua daqui.")
            registro.fechar()
            sys.stdout = sys.__stdout__
            return 130
        except RuntimeError as erro:
            # Falha esperada e explicável (arquivo ilegível, modelo sem acesso...):
            # mostra só a mensagem, sem assustar o usuário com um traceback.
            resultado["erro"].append(video.name)
            print(f"\n[ERRO] {erro}")
            print("\nO programa segue para o próximo arquivo.")
        except Exception:
            resultado["erro"].append(video.name)
            print(f"\n[ERRO] Falha inesperada em {video.name}:")
            traceback.print_exc(file=registro)
            print("\nO programa segue para o próximo arquivo.")
        finally:
            registro.fechar()
            descartar_saida_vazia(destino)

    # ---------------------------------------------------------------- resumo
    print(f"\n\n{'=' * 70}")
    print(f"  RESUMO — {dur(time.monotonic() - inicio)} no total")
    print("=" * 70)
    rotulos = {"transcrito": "Transcritos", "renomeado": "Nomes atualizados",
               "em_dia": "Já estavam prontos", "erro": "Com erro"}
    for chave, rotulo in rotulos.items():
        if resultado[chave]:
            print(f"\n{rotulo} ({len(resultado[chave])}):")
            for nome in resultado[chave]:
                print(f"  - {nome}")
    print(f"\nOs resultados estão em: {saida}")

    if resultado["erro"]:
        notificar("Transcrição terminou com erros",
                  f"{len(resultado['erro'])} arquivo(s) falharam. "
                  f"Veja o log em {saida}", notifica, urgencia="critical")
    else:
        feitos = len(resultado["transcrito"]) + len(resultado["renomeado"])
        notificar("Transcrição concluída",
                  f"{feitos} arquivo(s) prontos em {saida}"
                  if feitos else "Nada novo para processar.", notifica)

    sys.stdout = sys.__stdout__
    return 1 if resultado["erro"] else 0


if __name__ == "__main__":
    sys.exit(main())
