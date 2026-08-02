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
   e em [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0);
3. Gere um token em *Settings → Access Tokens* (permissão `read`);
4. Cole no `config.ini`, em `hf_token = `.

Depois do primeiro download o modelo fica guardado em `~/.cache/huggingface/` e o
token deixa de ser necessário — pode apagá-lo do arquivo.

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
