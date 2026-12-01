# Prompt — Automação de login no Cartola FC (Python)

Antes de escrever qualquer código, use a skill **grill-me** para me entrevistar sobre este projeto. Faça uma pergunta por vez, até entender bem os requisitos e os casos de borda. Só comece a implementar depois que eu confirmar que as decisões estão fechadas.

## Objetivo

Criar em **Python** um robô que entra no Cartola FC, faz login com as credenciais guardadas em um arquivo `.env` e chega à tela de escalação do time.

## Stack sugerida (confirme comigo na entrevista)

- **Playwright for Python** (`playwright`). Ele espera os elementos aparecerem sozinho e lida bem com páginas em React.
- `python-dotenv` para ler o `.env`.
- Ambiente virtual (`venv`) e `requirements.txt`.
- Log simples com o módulo `logging`.

## Credenciais

- Criar o `.env` com:
  ```
  CARTOLA_EMAIL=
  CARTOLA_SENHA=
  ```
- Criar um `.env.example` com as mesmas chaves, sem valores.
- Criar um `.gitignore` que ignore o `.env`, o `venv/` e arquivos de sessão/estado do navegador.
- Nunca escrever as credenciais no log nem no console.

## Fluxo da automação

### 1. Abrir a página de login

URL fornecida:
```
https://authx.globoid.globo.com/6860/login?url=https%3A%2F%2Fgoidc.globo.com%2Fauth%2Frealms%2Fglobo.com%2Fprotocol%2Fopenid-connect%2Fconfirm%3Fclient_id%3Dcartola-web%40apps.globoid%26response_type%3Dcode%26state%3DxYsZSSOWedlsS96EciFGdg%26tab_id%3Dm9T6Ox1bnuc%26redirect_uri%3Dhttps%3A%2F%2Fcartola.globo.com%2Flogin-callback.html%26prompt%3Dnone%26scope%3Dopenid+profile+glbid+birthdate%26nonce%3DTyIfOFmD7VSnpvuoekMI4w%26code_challenge_method%3DS256%26code_challenge%3DQjlHqKq_lx7Wpe4fRwreSt9FSr3uD2WB3k-s3BFdznE
```
⚠️ Essa URL contém `state`, `nonce` e `code_challenge`, que costumam valer para uma única sessão OAuth e podem expirar. Pergunte-me se é melhor abrir `https://cartola.globo.com` e clicar em "Entrar" para gerar uma URL de login nova a cada execução. Deixe a URL configurável.

### 2. Preencher o e-mail

Campo:
```html
<input id="«r0»" aria-invalid="true" aria-describedby="«r0»-error" placeholder="Ex: @gmail, @outlook, @yahoo, etc." autocomplete="username webauthn" class="Input__StyledInput-sc-1cbn5m9-3 eFyYZa" type="email" name="email">
```
- Preencher com `CARTOLA_EMAIL`.
- **Não use o `id` nem as classes** (`«r0»`, `eFyYZa` etc.): o React e o styled-components geram esses valores e eles mudam. Use `input[name="email"]`.

### 3. Clicar em "Continuar"

```html
<button type="submit" aria-disabled="false" formnovalidate="" class="Button__BaseButton-sc-1dl9u2w-0 Button__PrimaryButton-sc-1dl9u2w-1 bgyQDR bYeVKU">Continuar</button>
```
Seletor: `get_by_role("button", name="Continuar")`.

### 4. Preencher a senha

O campo de senha aparece depois do passo anterior:
```html
<input id="«r4»" aria-invalid="true" aria-describedby="«r4»-error" placeholder="Informe a sua senha" class="Input__StyledInput-sc-1cbn5m9-3 eFyYZa" type="password" name="password">
```
- Esperar o campo `input[name="password"]` ficar visível e preencher com `CARTOLA_SENHA`.

### 5. Clicar em "Entrar"

```html
<button type="submit" aria-disabled="true" formnovalidate="" class="Button__BaseButton-sc-1dl9u2w-0 Button__PrimaryButton-sc-1dl9u2w-1 bgyQDR bYeVKU">Entrar</button>
```
- O botão começa com `aria-disabled="true"`. Espere ele ficar habilitado depois de preencher a senha e só então clique (`get_by_role("button", name="Entrar")`).

### 6. Clicar em "Escalar o time"

Depois que o login terminar e a página do Cartola carregar:
```html
<a class="botao__1UPSB tipo-main__nTZvE tamanho-medium__3fPpQ  largura-full__3dk2o botao__1lL57 as-link__12m51" target="_self" href="https://cartola.globo.com/#!/fantasy">Escalar o time</a>
```
- Seletor: `get_by_role("link", name="Escalar o time")` ou `a[href*="#!/fantasy"]`. As classes têm hash e mudam.

### 7. Fechar o aviso de notificações (se aparecer)

Pode aparecer um card perguntando se quero receber notificações em tempo real. **Se aparecer, clique sempre em "Agora não"**:
```html
<button title="Agora não" type="button" class="cartola-button cartola-button--branco">Agora não</button>
```
- Seletor: `button[title="Agora não"]`.
- É **opcional**: espere alguns segundos e, se o card não aparecer, siga em frente sem erro.
- Esse card pode surgir em outros momentos, então crie uma função reutilizável `fechar_popup_notificacoes(page)`.

## Requisitos técnicos

- Código organizado em funções (`abrir_login`, `preencher_email`, `preencher_senha`, `ir_para_escalacao`, `fechar_popup_notificacoes`) e um `main.py`.
- Timeouts explícitos e mensagens de erro claras em cada etapa (por exemplo, "campo de senha não apareceu", "login falhou: credenciais inválidas ou captcha").
- Em caso de falha, salvar uma screenshot em `screenshots/` com data e hora no nome.
- Opção de rodar com o navegador visível ou em modo headless (variável `HEADLESS` no `.env`).
- Pergunte-me se devo salvar a sessão (`storage_state`) para não precisar logar toda vez.
- Escrever um `README.md` curto explicando a instalação (`pip install -r requirements.txt`, `playwright install chromium`) e como rodar.

## Pontos para levantar na entrevista (grill-me)

- O que o robô deve fazer **depois** de chegar à tela de escalação? (escalar automaticamente, ler dados, só deixar a tela aberta?)
- O que fazer se aparecer captcha ou verificação em duas etapas?
- Ele vai rodar manualmente ou agendado (Agendador de Tarefas do Windows)?
- Headless ou navegador visível por padrão?
- Usar a URL de login fixa ou partir da home do Cartola?
- Respeitar os termos de uso do Cartola FC: sem requisições em massa, ritmo humano entre as ações.

Comece agora pela entrevista com a skill grill-me.
