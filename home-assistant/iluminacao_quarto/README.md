# Controle da luz do quarto

Configuração de origem para `light.quarto_luz_do_quarto` (Tuya T120).

- `custom_sentences/pt-BR/quarto.yaml` estende `HassLightSet`; não substitui o intent nativo.
- `scenes.yaml` contém seis cenas reutilizáveis.
- `automations.yaml` contém uma automação por frases explícitas; brilho relativo é limitado a passos de 10 pontos e não liga uma lâmpada apagada.
- Cores usam `hs`; branco usa `color_temp_kelvin`. Não há transições ou efeitos presumidos.
- “Boa noite” sozinho não é gatilho; use “ative boa noite no quarto” ou “modo boa noite no quarto”.

Compatibilidade confirmada em runtime: modos `hs` e `color_temp`, Kelvin 2000–6500,
brightness 0–255. O teste real de “Mude a cor da luz do quarto para vermelho”
foi reconhecido pelo intent nativo e confirmado visualmente pelo proprietário.

Para implantar, faça backup seletivo de `/config/automations.yaml`,
`/config/scenes.yaml` e `/config/custom_sentences/pt-BR/quarto.yaml` (se existente),
copie os artefatos correspondentes e execute `ha core check`. Recarregue somente
`automation.reload`, `scene.reload` e `conversation.reload`. Rollback: restaurar
os três alvos do backup e repetir as recargas; não é necessário reiniciar o HA.

O único player detectado é a TV Box Android TV. Não foi confirmado um player de
música nem suporte a fontes musicais, então nenhum comando de reprodução foi criado.
