# Transcritor de Audiências

Transcreve vídeos de audiências judiciais e identifica **quem falou quando**.
Gera um texto para leitura, uma legenda e um arquivo de dados.

Você coloca os vídeos numa pasta e executa o programa. Nada mais.

---

## Como usar no dia a dia

1. Coloque os vídeos na pasta **`entrada`**.
2. Dê duplo-clique em **`Transcritor de Audiências`** (ou rode `./transcrever.sh`).
3. Espere. Uma notificação avisa quando terminar.
4. Os resultados aparecem em **`saida/<nome do vídeo>/`**.

Pode colocar vários vídeos de uma vez — eles são processados em fila. Depois de
transcrito, o vídeo é movido para a pasta `processados`, então rodar de novo não
refaz o trabalho.

> **O processamento é demorado.** Conte com cerca de **2h para cada 1h de
> gravação** num computador sem placa de vídeo dedicada. Um vídeo de 1h30 leva
> aproximadamente 3h. Dá para usar o computador normalmente enquanto roda, mas
> ele ficará mais lento.

### O que sai

Para um vídeo `audiencia.mp4`, a pasta `saida/audiencia/` conterá:

| Arquivo | Para que serve |
|---|---|
| `audiencia.txt` | Texto para leitura, com horário e locutor, precedido de um resumo explicativo |
| `audiencia.srt` | Legenda — abra junto com o vídeo em qualquer player |
| `audiencia.json` | Dados estruturados, para quem quiser processar por outro programa |
| `locutores.ini` | Onde você dá nome a cada voz (veja abaixo) |
| `processamento.log` | Registro do que aconteceu, útil se algo der errado |

---

## Dando nome aos locutores

O programa separa as vozes, mas **não tem como saber de quem elas são**. Na
primeira transcrição você recebe rótulos genéricos:

```
[00:00:04] SPEAKER_00:
Então, iniciando a audiência de instrução, processo 0000000-00...
```

Para trocar pelos nomes reais:

1. Abra o `.txt` e descubra quem é cada voz pelo conteúdo (normalmente o juiz se
   identifica logo no começo, e ele anuncia o nome de quem está com a palavra).
2. Abra o **`locutores.ini`** da mesma pasta e escreva os nomes:

   ```ini
   [locutores]
   SPEAKER_00 = Juiz
   SPEAKER_01 = Advogado da parte autora
   SPEAKER_02 = 1ª testemunha
   ```

   O arquivo já vem com dicas em cada rótulo: quanto tempo aquela voz falou,
   quando aparece pela primeira vez e um trecho de exemplo.

3. Execute o transcritor de novo. **Não é preciso mexer no vídeo** — o programa
   varre a pasta `saida`, percebe quais nomes mudaram e reescreve só o que
   precisa.

A troca de nomes leva **segundos**, porque nada é reprocessado. Você pode
corrigir os nomes quantas vezes quiser: basta editar o `locutores.ini` e rodar
outra vez.

---

## Ajustes (`config.ini`)

Abra o `config.ini` num editor de texto. Os dois ajustes que mais importam:

**Número de pessoas falando**

```ini
[diarizacao]
num_locutores = 6
```

Deixe `0` para o programa descobrir sozinho. Se você **souber** quantas pessoas
falam, informe — a separação das vozes melhora bastante.

**Velocidade × qualidade**

```ini
[transcricao]
modelo = large-v3-turbo
```

| Modelo | Velocidade | Qualidade |
|---|---|---|
| `small` | ~4× mais rápido | aceitável, erra termos técnicos |
| `large-v3-turbo` | padrão | muito boa — recomendado |
| `large-v3` | ~3× mais lento | a melhor, ganho pequeno em português |

Se tiver placa NVIDIA, `dispositivo = cuda` e `precisao = float16` deixam o
processo várias vezes mais rápido.

---

## Instalação

Em um computador novo, só é preciso ter o `ffmpeg`:

```bash
sudo apt install ffmpeg        # Ubuntu / Debian / Kali
```

Na primeira execução, o `transcrever.sh` monta o ambiente Python e baixa tudo o
que precisa sozinho (alguns minutos e cerca de 3 GB entre bibliotecas e
modelos). Não é preciso fazer mais nada.

### Duplo-clique

O atalho `Transcritor de Audiencias.desktop` funciona depois de:

- marcá-lo como confiável (clique direito → *Permitir execução* / *Confiar*), e
- se quiser vê-lo no menu de aplicativos, copiá-lo para `~/.local/share/applications/`.

Se você mover a pasta do projeto de lugar, edite as linhas `Exec=` e `Path=`
desse arquivo com o novo caminho.

### Token do Hugging Face

O modelo que separa as vozes é de acesso controlado e exige aceitar os termos de
uso **uma única vez**:

1. Crie conta em [huggingface.co](https://huggingface.co);
2. Aceite os termos em [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
   **e** em [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0)
   — são dois aceites separados;
3. Gere um token em *Settings → Access Tokens* (permissão `read` basta);
4. Cole no `config.ini`, em `hf_token = `.

#### O token serve só para baixar

Ele autentica o **download** do modelo. Assim que os arquivos chegam ao disco, o
token nunca mais é consultado: as execuções seguintes leem direto do cache, sem
rede e sem autenticação. Por isso o campo é opcional — numa máquina que já
baixou os modelos, o programa roda com `hf_token` vazio.

Consequência prática: **você pode apagar o token do `config.ini` depois da
primeira transcrição bem-sucedida.** É o mais seguro, já que esse arquivo é
versionado pelo git.

#### Onde o token fica guardado

Em lugar nenhum, a menos que você queira. O programa lê o valor, usa e descarta;
nada é gravado. Os locais que ele consulta, nesta ordem:

| Local | Como usar |
|---|---|
| `config.ini`, campo `hf_token` | o caminho normal |
| Variável de ambiente `HF_TOKEN` | `export HF_TOKEN=hf_xxx` — não toca no arquivo versionado |
| `~/.cache/huggingface/token` | criado por `huggingface-cli login`, se você preferir |

Se nenhum estiver preenchido e os modelos ainda não estiverem em cache, a falha
acontece na etapa 3 — ou seja, **depois** de a transcrição inteira já ter rodado.
Não se perde o trabalho: a transcrição fica em cache e a próxima execução retoma
direto da separação de vozes. Mas é chato, então preencha antes.

#### Onde os modelos ficam

```
~/.cache/huggingface/hub/
├── models--mobiuslabsgmbh--faster-whisper-large-v3-turbo   1,6 GB
├── models--pyannote--speaker-diarization-3.1                28 KB
├── models--pyannote--segmentation-3.0                      5,7 MB
└── models--pyannote--wespeaker-voxceleb-resnet34-LM         26 MB
```

Esse cache é do usuário, não do projeto: vale para qualquer pasta e sobrevive a
apagar e reclonar o repositório. Se você limpá-lo, precisará do token de novo.

**Atalho para instalar em outra máquina sem token e sem download:** copie a
pasta `~/.cache/huggingface/hub/` de um computador que já funciona para o mesmo
caminho no novo. São ~1,7 GB e dispensa as duas coisas.

---

## Limitações que você precisa conhecer

**A separação de vozes erra com participação remota.** Quando alguém participa
por telefone ou link de vídeo, a qualidade do áudio muda a "assinatura" da voz e
o modelo pode juntar duas pessoas no mesmo rótulo ou dividir uma pessoa em dois.
Em trechos assim, guie-se pelo padrão pergunta/resposta em vez do rótulo. Isso
já ocorreu em uso real: numa audiência com seis participantes, a testemunha que
entrou por link remoto foi parcialmente fundida com o advogado que a inquiria,
mesmo com o número de locutores informado corretamente.

**Nomes próprios são a parte mais frágil.** Nomes de pessoas, lugares e números
de processo erram com frequência — um sobrenome pouco comum quase sempre sai
com a grafia errada, e de forma consistente ao longo de todo o arquivo.
Confira sempre.

**Não é documento oficial.** É transcrição automática sem revisão humana. Confira
contra o áudio antes de qualquer uso processual.

---

## Se algo der errado

| Sintoma | O que fazer |
|---|---|
| `ffmpeg: command not found` | `sudo apt install ffmpeg` |
| Erro 401 / falha ao baixar o modelo de vozes | Token não preenchido ou termos não aceitos — veja a seção do Hugging Face |
| Muito lento | Use `modelo = small` no `config.ini`, ou `dispositivo = cuda` se tiver placa NVIDIA |
| Locutores demais ou de menos | Informe o número exato em `num_locutores` |
| Processo interrompido no meio | Rode de novo: a transcrição já feita é aproveitada, ele continua de onde parou |
| Quero refazer um vídeo do zero | Apague a pasta dele dentro de `saida` e devolva o vídeo para `entrada` |

O arquivo `processamento.log` dentro da pasta de saída registra tudo o que
aconteceu, inclusive o erro completo.

---

## Estrutura do projeto

```
videoTranscriber/
├── entrada/                  ← coloque os vídeos aqui
├── saida/                    ← resultados, uma pasta por vídeo
├── processados/              ← vídeos já transcritos
├── config.ini                ← ajustes
├── transcrever.sh            ← execute este
├── Transcritor de Audiencias.desktop
├── processar_pasta.py        ← controla a fila e as pastas
├── transcrever_audiencia.py  ← motor: transcrição e separação de vozes
└── requirements.txt
```

### Uso avançado

O motor continua funcionando sozinho, para um arquivo só, com controle fino:

```bash
./venv/bin/python transcrever_audiencia.py video.mp4 --num-speakers 6 --model large-v3
./venv/bin/python transcrever_audiencia.py --help
```

---

## Como funciona

```
Vídeo
  │
  ▼ ffmpeg
Áudio mono 16 kHz
  │
  ├──▶ faster-whisper ──────▶ o que foi dito, com horários
  │
  └──▶ pyannote.audio ──────▶ quando cada voz falou
                │
                ▼ cruzamento por sobreposição de tempo
        texto + horário + locutor  ──▶  .txt  .srt  .json
```

**Transcrição** — `faster-whisper`, reimplementação otimizada do Whisper (OpenAI).
Recebe um prompt inicial com vocabulário jurídico brasileiro para acertar termos
como *tutela antecipada* e *oitiva*. Silêncios longos são descartados antes.

**Separação de vozes** — `pyannote.audio` produz intervalos do tipo
*(início, fim, voz)*. Cada trecho transcrito recebe a voz com maior sobreposição
de tempo.

**Retomada** — a transcrição é gravada em cache assim que termina. Se o programa
for interrompido depois disso, a próxima execução pula direto para a separação de
vozes.

---

## Stack técnica

**Linguagem e execução**

| Componente | Versão | Papel |
|---|---|---|
| Python | 3.10+ (validado em 3.12.3) | linguagem do programa |
| Bash | — | `transcrever.sh`, prepara o ambiente e dispara o Python |
| ffmpeg / ffprobe | 6.1+ | extração e medição do áudio |
| venv | — | isolamento das dependências, dentro da própria pasta |

**Reconhecimento de fala**

| Biblioteca | Versão | Papel |
|---|---|---|
| `faster-whisper` | 1.2.1 | API do Whisper: VAD, janelamento, decodificação |
| `ctranslate2` | 4.7.1 | motor de inferência (C++), quantização int8 |
| `onnxruntime` | 1.24.4 | detector de atividade vocal (Silero VAD) |
| `av` | 17.0.0 | decodificação de áudio |
| `tokenizers` | 0.22.2 | tokenização do texto |

**Separação de locutores (diarização)**

| Biblioteca | Versão | Papel |
|---|---|---|
| `pyannote.audio` | 4.0.4 | pipeline de diarização ponta a ponta |
| `torch` / `torchaudio` | 2.11.0 | backend de rede neural |
| `pytorch-lightning` | 2.6.1 | carregamento dos checkpoints |
| `speechbrain` | 1.1.0 | extração de embeddings de voz |
| `scipy` / `numpy` | 1.17.1 / 2.4.4 | agrupamento e álgebra |
| `soundfile` | 0.13.1 | leitura do WAV |

São ~114 pacotes no total, somando 1,8 GB. As dependências diretas estão em
`requirements.txt`; o resto é transitivo.

**Modelos**

| Modelo | Tamanho | Origem | Acesso |
|---|---|---|---|
| `faster-whisper-large-v3-turbo` | 1,6 GB | `mobiuslabsgmbh` | aberto |
| `speaker-diarization-3.1` | 28 KB | `pyannote` | exige aceite + token |
| `segmentation-3.0` | 5,7 MB | `pyannote` | exige aceite + token |
| `wespeaker-voxceleb-resnet34-LM` | 26 MB | `pyannote` | aberto |

O `speaker-diarization-3.1` é só um arquivo de configuração: ele orquestra os
outros dois, que fazem o trabalho pesado.

**Formato interno**

O áudio é normalizado para **WAV PCM 16 bits, mono, 16 kHz** — a taxa em que
tanto o Whisper quanto o pyannote foram treinados. A unidade de dados é a
`TranscriptSegment` (`início`, `fim`, `texto`, `locutor`, `id_do_locutor`),
serializada em JSON. O `.txt` e o `.srt` são derivados dela, o que permite
regerá-los sem reprocessar nada.

**Desempenho medido**

Numa audiência real de **1h28m53s**, em Intel Core i7-1165G7 (8 núcleos,
19 GB RAM, **sem GPU**), com `large-v3-turbo` em int8:

| Etapa | Tempo | Proporção |
|---|---|---|
| Extração do áudio | ~40 s | 0,01× |
| Transcrição | 32 min | 0,36× |
| Separação de vozes | 1h48 | 1,22× |
| **Total** | **~2h20** | **~2,2×** |

A separação de vozes domina o custo — 98% dela está na extração de embeddings,
que é a parte que mais se beneficia de GPU. Com placa NVIDIA, o total cai para
dezenas de minutos.
