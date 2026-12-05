<p align="center"><img src="assets/icon.png" width="96" alt=""></p>

<h1 align="center">Claude Usage</h1>
<p align="center">O uso da sua conta do Claude na bandeja do Windows: sessão, semana e avisos.</p>

<p align="center"><b><a href="../../releases/latest">⬇ Baixar o instalador</a></b></p>

---

## O que ele faz
- Fica só na **bandeja**, perto do relógio. O ícone mostra o **% da sessão atual** e muda de cor
  (verde → laranja → vermelho).
- **Clique no ícone** e abre um painel no estilo do app Saúde da Apple:
  - **anéis** da sessão (5 h), da semana e do limite por modelo
  - gráfico **Esta semana**, com quanto do limite você gastou em cada dia
  - todos os limites, com o horário em que cada um renova
  - modo claro/escuro, que segue o Windows
- **Avisos** do Windows quando você passa de 50, 75, 90 e 100%, e quando o limite renova.
- **Ajustes** no próprio painel (engrenagem): quando avisar, iniciar com o Windows, trocar de conta.

## Instalar
1. Baixe o `ClaudeUsage-Setup-x.y.z.exe` na página de [Releases](../../releases/latest) e abra.
2. Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações → Executar assim mesmo**.
   Isso aparece porque o app não tem assinatura digital paga; o código está todo aqui no repositório.
3. Clique no ícone na bandeja → **Conectar ao Claude** → faça login normalmente. Pronto.

> Se o ícone não aparecer, clique na setinha **^** perto do relógio. Para deixá-lo sempre visível,
> arraste-o para a barra de tarefas.

## Conectar à conta
- **Conectar ao Claude**: abre a tela de login do claude.ai. Quando você entra, o app guarda a sessão
  sozinho e fecha a janela. Se o login pelo Google reclamar do navegador, use **e-mail** (o Claude manda
  um código).
- **Usa o Claude Code?** O app detecta o login dele e oferece usar sem precisar entrar de novo.
- **Plano B**: Ajustes → *Colar chave de sessão manualmente* (cookie `sessionKey` do claude.ai:
  F12 → Application → Cookies).

A sessão fica salva **só no seu computador**, em `%APPDATA%\ClaudeUsageTray\config.json`. O app só fala
com `claude.ai` e `api.anthropic.com`. Cada pessoa conecta a própria conta.

## Publicar uma versão nova (para quem mantém o repositório)
O GitHub gera o instalador sozinho (`.github/workflows/release.yml`):
1. Mude `VERSION` em `claude_usage.py`.
2. Crie uma tag e envie: `git tag v1.0.1 && git push --tags`
   (ou crie um Release pela página do GitHub com a tag `v1.0.1`).
3. Em alguns minutos o `ClaudeUsage-Setup-1.0.1.exe` aparece na página de Releases. O link
   "Baixar o instalador" lá em cima sempre aponta para a versão mais nova.

Para gerar no seu PC: rode `build.bat` (ele acha ou instala o Python 3.12 sozinho; versões mais novas ainda não funcionam). Para sair também o instalador, instale antes o [Inno Setup 6](https://jrsoftware.org/isdl.php) .
Para mudar o ícone: edite `tools/make_icon.py` e rode `python tools/make_icon.py`.

## Limitações
- Nos planos Pro/Max o Claude mostra **% do limite**, não número de tokens, então o app usa porcentagem.
  Também não existe limite "diário": existe a sessão de 5 horas e o semanal. O gasto por dia do gráfico
  é calculado pelo app a partir das leituras que ele guarda.
- Os endereços usados são os internos do site e do Claude Code, não uma API oficial. Se mudarem,
  o app precisa de uma atualização.
- Precisa do Windows 10 (1809+) ou 11 com o WebView2, que já vem no Windows 11 e na maioria dos Windows 10.
