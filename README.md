# Luna Automações & Controlador Audiovisual

![Home Assistant](https://img.shields.io/badge/Home_Assistant-YAML-41BDF5?style=flat-square&logo=homeassistant&logoColor=white)
![n8n](https://img.shields.io/badge/n8n-Workflows-EA4B71?style=flat-square&logo=n8n&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Systemd](https://img.shields.io/badge/Linux-systemd_timers-222736?style=flat-square)

Camada de automação residencial, orquestração de mídia e resiliência operacional do **Ecossistema Luna**. Reúne automações declarativas do Home Assistant, workflows n8n desacoplados, rotina de backup automatizado via `systemd` e um **Controlador Audiovisual Unificado** em Python com guarda de idempotência e proteção de concorrência.

---

## Arquitetura de Integração

```mermaid
flowchart LR
    U["Comando (Voz / Painel Luna)"] --> HA["Home Assistant\n(Intents PT-BR + Cenas)"]
    HA -->|"Webhook autenticado"| N8N["n8n Workflows\n(Validação e Roteamento)"]
    N8N -->|"REST + Idempotency Key"| CTRL["Jarvis Controller\n(Python / FastAPI)"]
    CTRL --> FACADE["Controlador Audiovisual\n(Políticas + Concorrência)"]
    FACADE -->|"JSON-RPC"| KODI["Kodi Media Center"]
    FACADE -->|"Remote Protocol"| ATV["Android TV Remote"]
    SYS["systemd timer"] -->|"Backup diário + Retenção 7d"| HA
```

---

## O que está incluído

### 1. Iluminação & Cenas (`home-assistant/iluminacao_quarto/`)
- Controle completo de lâmpadas RGB/CCT com **frases customizadas em PT-BR** (`custom_sentences/pt-BR/quarto.yaml`).
- Seis cenas pré-configuradas (`scenes.yaml`) e automação parametrizada com alvo único para comandos naturais sem ambiguidade.

### 2. Fluxos de Mídia & Consultas (`home-assistant/` + `n8n/`)
- Blueprints de integração Home Assistant → n8n para pesquisa de filmes, séries e consultas domésticas.
- Separação clara entre validação de entrada no n8n e execução segura no controlador interno (nenhum segredo hardcoded; autenticação via cabeçalhos configuráveis).

### 3. Controlador Audiovisual Unificado (`controlador-audiovisual/`)
- Fachada Python (`unificado.py`, `controlador.py`) que orquestra **Kodi JSON-RPC** e **Android TV Remote** com:
  - **Idempotência obrigatória** para evitar comandos duplicados.
  - **Bloqueio de segurança com player ativo** (não interrompe reprodução em andamento sem confirmação).
  - **Gestão segura de credenciais** (`credenciais.py`) via variáveis de ambiente ou cofre DPAPI local, sem expor tokens em URLs ou logs.

### 4. Microserviço Bridge (`jarvis-controller/`)
- Serviço HTTP interno (`GET /healthz`, `POST /v1/search`) isolado em rede Docker privada, autenticando chamadas por cabeçalho dedicado.

### 5. Backup Automatizado (`systemd/`)
- Unit `luna-backup-ha.service` e agendamento `luna-backup-ha.timer` para snapshots periódicos do Home Assistant com política de retenção de 7 dias.

---

## Configuração Local

1. Copie o arquivo de variáveis de ambiente:
   ```bash
   cp .env.example .env
   ```
2. Preencha os endereços locais do seu Home Assistant, n8n e Kodi no `.env` (nunca versione credenciais reais).
3. Importe os arquivos JSON de `n8n/` na sua instância do n8n e ajuste as URLs dos webhooks.
4. Inclua os YAMLs de `home-assistant/` nos packages do seu Home Assistant, configurando `JARVIS_N8N_WEBHOOK_KEY` no `secrets.yaml`.

---

## Ecossistema Luna

| Projeto | Descrição |
| :--- | :--- |
| [**luna-ha**](https://github.com/brusiqueira9/luna-ha) | Central de Comando 4.0 (TypeScript, React Three Fiber, ECharts) e Luna Home 2.0 para Home Assistant |
| [**luna-fusion**](https://github.com/brusiqueira9/luna-fusion) | Painel residencial tátil `ha-fusion` em React 19 + Three.js + Modo Vertical |
| [**luna-tablet**](https://github.com/brusiqueira9/luna-tablet) | PWA portrait mural para tablet de parede (compatível com Chrome 95+) |
| [**luna-carreiras**](https://github.com/brusiqueira9/luna-carreiras) | Plataforma full stack de gestão de candidaturas, agenda e processos seletivos |
| [**luna-automacoes**](https://github.com/brusiqueira9/luna-automacoes) | Automações Home Assistant, fluxos n8n e Controlador Audiovisual em Python *(este repositório)* |
| [**luna-design**](https://github.com/brusiqueira9/luna-design) | Design System 4.0, tokens, folhas de estilo e showcase interativo |
