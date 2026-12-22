# MyTools

Canivete suíço **offline** para PDF, imagens e mídia, com interface gráfica e linha de comando.
Roda no Linux e no Windows. Nada é enviado para a internet; a única conexão é para baixar
os modelos de IA (remover fundo) na primeira vez que forem usados.

## Ferramentas (56)

**PDF (20):** juntar (PDFs e imagens), dividir, extrair/reordenar páginas, excluir páginas, girar,
recortar margens, comprimir, reparar, proteger (AES-256), desbloquear, marca d'água, numerar páginas,
PDF → imagem, imagem → PDF, extrair imagens, extrair texto, várias páginas por folha,
editar metadados, remover páginas em branco, intercalar frente e verso.

**Imagem (17):** juntar imagens (lado a lado, empilhadas, grade/colagem), dividir em partes,
encaixar em proporção sem cortar, bordas e cantos arredondados, ajustes e filtros, marca d'água,
imagens → GIF/WEBP animado, extrair quadros de GIF, gerar ícones e favicon, HEIC (iPhone) → JPG,
redimensionar, recortar (selecionando na imagem), converter (PNG, JPG, WEBP, AVIF, ICO, HEIC…),
comprimir, girar/espelhar, remover metadados (EXIF), **remover fundo com IA**.

**Converter (7):** Office → PDF (LibreOffice), PDF → Word, PDF → Excel, PDF → PowerPoint,
SVG → PNG/JPG/PDF, HTML/TXT → PDF, e-book (EPUB, MOBI, FB2, CBZ…) → PDF.

**Mídia (12, via FFmpeg):** juntar vídeos, juntar áudios, converter vídeo, comprimir vídeo,
cortar vídeo ou áudio, vídeo → GIF, extrair/converter áudio, extrair quadros, girar vídeo,
mudar velocidade, remover áudio, imagens → vídeo (slideshow).

## Download

Baixe a versão mais recente em **[Releases](https://github.com/medeirosdev/MyTools/releases)**.

**Windows:** extraia `MyTools-windows-x64.zip` e abra `MyTools\MyTools.exe`.
Para a linha de comando, use `mytools-cli.exe`.

**Linux:** extraia e instale para o seu usuário (com atalho no menu e o comando `mytools`):

```bash
tar xzf MyTools-linux-x64.tar.gz
./MyTools/install.sh           # ./MyTools/install.sh --uninstall para remover
```

Ou rode direto, sem instalar: `./MyTools/MyTools`.

### Programas opcionais

- **LibreOffice**, para "Office para PDF"
- **FFmpeg**, para as ferramentas de mídia (Linux: `sudo apt install ffmpeg`; Windows: `winget install ffmpeg`)

O app avisa quando alguma ferramenta precisa de um deles.

## Linha de comando

Sem argumentos, abre a interface. Com argumentos, roda direto:

```bash
mytools list                                        # lista as ferramentas
mytools pdf-merge a.pdf b.pdf -o saida/
mytools pdf-compress relatorio.pdf --level high
mytools image-remove-bg foto.jpg --background white --crop
mytools image-resize *.jpg --mode width --width 1280
mytools pdf-split livro.pdf --mode ranges --ranges "1-10, 11-20, 21-"
mytools <ferramenta> -h                             # opções de cada uma
```

Por padrão, o resultado vai para a mesma pasta do arquivo original, nunca sobrescreve nada.

## Desenvolvimento

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pyinstaller pytest
PYTHONPATH=src .venv/bin/python -m mytools      # abre a interface
.venv/bin/python -m pytest                      # testes
./scripts/build_linux.sh                        # build local -> release/MyTools-linux-x64.tar.gz
```

### Nova versão (gera o `.exe` e o Linux no GitHub Releases)

```bash
git tag v0.2.0
git push origin v0.2.0
```

O workflow `.github/workflows/release.yml` builda no Windows e no Ubuntu, roda os testes e
publica os dois pacotes na release.

### Como adicionar uma ferramenta

Cada ferramenta é uma função com o decorator `@tool` em `src/mytools/core/`. A interface e a
linha de comando são geradas a partir das opções declaradas:

```python
@tool("pdf-exemplo", "Meu exemplo", "pdf", "O que ela faz.", "pdf", options=[
    Option("nivel", "Nível", "int", 5, min=1, max=10),
])
def exemplo(ctx, path, nivel):
    dest = ctx.out(f"{path.stem}_exemplo", ".pdf")
    ...
    return [dest]
```

## Estrutura

```
src/mytools/
├── registry.py      # registro de ferramentas, opções, execução
├── core/            # pdf.py, image.py, convert.py, media.py
├── cli.py           # linha de comando (gerada do registro)
└── gui/             # interface PySide6 (Qt)
```

## Licença

Uso pessoal. O PyMuPDF é AGPL-3.0: se o app for distribuído comercialmente, essa licença precisa ser considerada.
