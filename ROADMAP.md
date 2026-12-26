# Entrega da versão 2.0.0

## Fase 24 · Encerramento

- [x] Preparar a versão sem o marcador de candidata e revisar as notas e instruções de instalação, atualização e retorno.
- [x] Conferir a identidade da versão antes de preparar o manifesto. Separar os arquivos de ensaio dos pacotes definitivos.
- [x] Homologação da RC5 em campo. Em 26/12/2026, Igor confirmou a conclusão de todos os testes previstos, sem falhas nem itens pendentes. Aceite por relato do responsável, sem medições adicionais anexadas.
- [x] Incluir os avisos específicos do ICU e do OpenSSL para Windows e conferir os textos no empacotamento.
- [ ] Concluir a revisão de distribuição de terceiros e conferir as proteções dos repositórios, das tags e do ambiente de publicação.
- [ ] Após autorização, integrar o commit aprovado, criar a tag protegida e conferir os testes dos arquivos definitivos.
- [ ] Assinar localmente esses arquivos, verificar a assinatura e ensaiar instalação, migração e retorno em máquinas limpas.
- [ ] Após a confirmação final, publicar, baixar e validar os quatro arquivos do canal público. Registrar a entrega e o prompt de encerramento.

Se algum requisito estiver pendente, preservar a versão disponível e retomar a partir do item correspondente. As fases anteriores abaixo documentam o histórico do projeto.

## Validação reproduzível

- Execute `python tests/verificar_suite.py .` para os 56 critérios de regressão. A opção `--json` gera resultados por critério.
- Execute `python -m unittest discover -s tests -p "test_*.py"` para verificar medições sob carga, privacidade, compatibilidade do histórico, ferramentas nativas e mudança de interface.
- A simulação usa dados conhecidos para verificar cálculos e falhas. A velocidade da conexão e a disponibilidade externa dos servidores exigem medições em campo.
- Os fluxos de homologação em branches `fase-*` compilam e abrem o pacote no Windows e no Linux. A verificação de loopback usa Equipamentos, Ping e Traceroute com 127.0.0.1. A matriz Linux verifica o mesmo arquivo em contêineres do Ubuntu 24.04, Debian 13 e Fedora 43.

## Fase 23 · Homologação final da RC5

O escopo da versão 2.0.0 está fechado. As verificações abaixo consolidam os roteiros anteriores. Uma nova ideia de produto fica para manutenção futura. As instruções das candidatas anteriores servem como histórico.

- [x] Revalidar localmente os dois pacotes da Fase 21 e os 384 arquivos nativos. Comparar o conteúdo dos avisos do Qt com os textos incluídos no código.
- [x] Conferir a reabertura de perfis sintéticos, restauração interrompida e preservação dos dados, RRT e relatórios. Exercitar falha e recuperação de serviço, velocidade por HTTPS de laboratório e iPerf3 no próprio computador.
- [x] Receber o resultado dos testes físicos da RC5. Em 26/12/2026, o responsável confirmou a homologação completa. O aceite vale para a candidata testada. A instalação dos pacotes assinados exige nova conferência.
- [ ] Conferir a revisão de terceiros, as proteções da principal e das tags, a retirada da credencial antiga e o ambiente de publicação. Seguir o [guia de distribuição](DISTRIBUICAO.md).
- [x] Avançar para a preparação final com os resultados de campo e de laboratório. Preservar a versão pública até as autorizações de integração e de publicação.

## Fase 22 · Conferência da distribuição

- [x] Igor conferiu o arquivo, a abertura e a chave da RC5. A cópia de referência continua sendo a da Fase 21. A Fase 22 mantém o código do aplicativo e o número da versão.
- [x] Remover da principal antiga somente a publicação automática ao criar tags. A versão pública permanece na v1.3.0.
- [x] Reunir a validação de Windows, Linux e perfil em uma execução, comparar os dois pacotes com os respectivos inventários e guardar os avisos para revisão.
- [x] Separar a verificação manual da publicação. Exigir proteção da tag e da principal, conferência do commit, execução de origem e assinatura independente.
- [ ] Conferir a persistência após reiniciar, os relatórios, a medição no provedor, o Wi-Fi e o iPerf3 em equipamentos reais. Exercitar recuperação em perfil descartável.
- [ ] Revisar os termos e fontes dos componentes distribuídos. Configurar as proteções e o ambiente descritos no [guia](DISTRIBUICAO.md). Verificar a retirada da credencial antiga.
- [ ] Promover a estável somente com autorização separada. Repetir a validação nos pacotes definitivos, assinar localmente e verificar a primeira instalação.

## Fase 21 · Bibliotecas nativas e verificação em campo

- [x] Unificar a configuração de empacotamento para Windows e Linux. Excluir o módulo interativo Readline e preservar o executável único sem console.
- [x] Exibir as bibliotecas na tela de avisos e confrontar os hashes do inventário com o conteúdo empacotado nos dois sistemas. Guardar os inventários de cada execução separadamente.
- [x] No Windows, usar Python 3.14 no empacotamento e Schannel no Qt. Conferir a recusa de certificado local desconhecido nas duas plataformas.
- [x] Conferir arquivo, abertura e impressão digital da RC5.
- [ ] Validar migração, retorno e medições de campo por plataforma.
- [ ] Concluir a revisão de distribuição de terceiros, incluindo Qt e Windows. Registrar as pendências antes de promover a versão.
- [ ] Com autorização separada, gerar os pacotes estáveis, colher a assinatura independente do responsável e validar a instalação.

## Fase 20 · Chave e homologação final

- [x] Separar o assistente offline de Windows do aplicativo e testar geração, reabertura, divergências e recuperação da parte pública. Manter a chave privada fora dos canais de entrega.
- [x] Conferir a impressão digital da chave pública na tela Sobre e no código. Incluir o inventário e a pesquisa de avisos de terceiros nos dois pacotes.
- [x] Ampliar o ensaio HTTPS com a troca de candidata para estável do mesmo número, recusa de chave ausente e ausência de nova oferta após atualizar.
- [x] Receber apenas a parte pública e conferir com Igor a impressão digital no assistente. A RC4 incorpora a chave pública. Os testes comparam o SHA-256 exibido em Sobre com a referência confirmada e recusam uma assinatura de laboratório.
- [ ] Conferir a RC4 na máquina de Igor, incluindo o valor copiado em Sobre e os históricos após a migração. A primeira assinatura de distribuição ainda depende da chave privada local.
- [ ] Homologar em computadores reais, conferir a primeira instalação e a recuperação do perfil. Fechar a revisão de bibliotecas nativas e avisos do Qt antes de autorizar a distribuição.
- [ ] Somente com autorização de Igor, promover a revisão aprovada, assinar os pacotes da tag na máquina de custódia e conferir a distribuição real.

## Fase 19 · Distribuição assinada

- [x] Implementar a exigência de Igor de assinatura independente antes da publicação. Documentar a geração e a guarda da chave, rotação, resposta a incidentes e verificação inicial no [guia](DISTRIBUICAO.md).
- [x] Usar a mesma definição da assinatura no aplicativo e na preparação dos arquivos. Bloquear ofertas sem assinatura válida. Separar compilação por tag e publicação manual dos mesmos pacotes.
- [x] Preparar notas, instruções de instalação e plano de retorno. Testar adulteração, chave diferente, manifesto, interrupção, recusa de regressão e transição de candidata para estável.
- [ ] Concluir as medições físicas da Fase 17 e a revisão dos avisos e licenças de terceiros. Registrar a homologação real da candidata.
- [ ] Validar a primeira instalação assinada por um canal independente. Manter a chave privada fora do repositório.
- [ ] Com autorização para promover a estável, integrar a revisão, preparar os pacotes por tag, conferir os hashes e assinar localmente. Publicar os mesmos arquivos e verificar a atualização e o retorno em campo.

## Fase 18 · Segurança e candidata 1.21.0 RC1

- [x] Identificar a candidata e impedir sua publicação pelo comando de distribuição. Preservar o canal público e a atualização manual.
- [x] Conferir o manifesto SHA256SUMS, os metadados e o pacote. Limitar tamanho e tempo, permitir cancelar a consulta e o download, recusar arquivo de formato trocado e preservar a versão anterior.
- [x] Restringir as variáveis entregues ao iPerf3. Revisar as chamadas de utilitários e o envio de credenciais em consultas públicas do atualizador.
- [x] Substituir a conversão de PNG para ICO pelo Qt no Windows e excluir PIL dos pacotes. O inventário da primeira compilação sinalizou o aviso GHSA-rr9w-vmjp-9cg9 no Pillow 13.0.0.
- [x] Reduzir as dependências do Qt e incluir inventário de versões, licenças declaradas e avisos do PyPI nos dois fluxos de compilação. Incluir ensaio HTTPS local com os pacotes gerados.
- [ ] Registrar resultados em instalações físicas e concluir as verificações da fase 17. Testar a passagem entre versões empacotadas e o retorno com cópia do perfil. Manter a publicação pública separada.
- [x] Política de assinatura independente definida na Fase 19.
- [ ] Fechar a revisão de licenças e avisos de terceiros para o pacote de distribuição. Revisar pendências de bibliotecas nativas em máquinas limpas.

## Fase 17 · Homologação geral e ajustes

- [x] Limitar a exclusão ao filtro escolhido, incluindo RRT e registros antigos de MTR. Verificar cancelamento, falha de gravação e limpeza separada do Speed Test.
- [x] Priorizar o rádio da interface ativa em máquinas com duas interfaces Wi-Fi. Distinguir DNS inconclusivo de falha e preservar o total de falhas após recuperação. Ocultar leituras antigas nas pausas.
- [x] Associar o relatório de rede local aos parâmetros medidos e conferir o limite por fluxo quando informado pelo iPerf3. Manter a página dos incidentes ao ocultar ou revelar os nomes no NOC.
- [x] Ensaiar a migração de 1.19.0, os perfis descartáveis, falha e recuperação de HTTP local, iPerf3 em loopback, o Speed Test com HTTPS de laboratório e as 16 telas a 100% e 125% em Qt offscreen.
- [x] Criar ensaio de transporte com os passos `origem`, `retorno` e `conferir` de `python -I scripts/validar_perfil.py ETAPA PASTA`. Use uma pasta nova, compartilhada apenas entre as três etapas. Os dados e a senha do ensaio são públicos e fictícios. O script usa perfis temporários.
- [ ] Conferir o resultado dos três passos no Windows, Linux e Windows. Registrar contagens e tempo de recuperação. Validar também uma instalação comum com um perfil de teste maior.

## Fase 16 · Teste de vazão na rede local com iPerf3

- [x] Implementar cliente TCP opcional com envio, recebimento reverso, origem definida, um ou quatro fluxos, duração e estimativa de tráfego. Preservar o teste de internet.
- [x] Mostrar Mbps, MB, duração, retransmissões disponíveis e intervalos. Permitir cancelamento, exportação e registro no diário com privacidade.
- [x] Verificar o cliente com iPerf3 em loopback no Linux, sem alterar o perfil do usuário. Testar em separado a recusa de destino inválido, mudança de rota, falha parcial, limite de tempo e saída inválida.
- [ ] Homologar em duas máquinas físicas. Registrar versão e origem do iPerf3, sistema, interfaces, parâmetros, medições e limitações. Usar o mesmo servidor em todos os cenários. Repetir com um e quatro fluxos. Comparar com o cliente de terminal usando as mesmas opções.
- [ ] Validar o executável Windows selecionado manualmente e os pacotes das distribuições Linux. Testar caminho com espaços, instalação ausente, servidor ocupado, porta incorreta e cancelamento. Conferir fechamento e reabertura do perfil.

## Fase 15 · Qualidade do Wi-Fi, incidentes e armazenamento

- [ ] Testar por 60 segundos perto do roteador e no local de lentidão. Comparar os tempos de resposta até o roteador e até a internet. Verificar sinal, jitter, perda, rádio e permissões do driver no Windows e no Linux.
- [ ] No modo contínuo, alternar para o cabo, voltar ao Wi-Fi e parar a coleta. Conferir a pausa e a retomada sem atribuir dados do cabo ao Wi-Fi. Testar também o fechamento durante uma rodada.
- [ ] Conferir o diário e o resumo após reiniciar. Exportar PDF, TXT e CSV com as duas opções de privacidade. Verificar a ausência de SSID, MAC, IP e nome da interface no modo protegido.
- [ ] Conferir ranking, recorrência e linha do tempo no relatório do NOC, inclusive troca de equipamento e identificadores ocultos.
- [ ] Simular prazos em Armazenamento. Confirmar que a prévia preserva os dados e que o prazo do NOC preserva os incidentes. Validar a restauração de um backup anterior.
- [x] Levar a medição de vazão local com iPerf3 para a Fase 16.

## Fase 14 · Comparativos do NOC e compartilhamento

- [ ] Abrir um perfil da versão 1.16.0, conferir RRT e testar a velocidade automática. Confirmar que o prazo do NOC inicia em 8 dias e que 15 dias pode ser selecionado após salvar.
- [ ] Conferir hora, dia e semana com um equipamento e com todos. Verificar os horários das duas janelas e as lacunas. O minuto atual só entra no resumo.
- [ ] Simular piora de disponibilidade, de latência e de serviço separadamente em laboratório. Validar os quatro estados com coletas interrompidas e troca de serviço.
- [ ] Alternar **Ocultar identificadores**. Conferir nomes, referências, detalhes dos incidentes e horários nos arquivos PDF, CSV e TXT. O perfil e os relatórios anteriores devem continuar intactos.
- [ ] Recusar e aceitar o encurtamento do prazo em um perfil de teste. Conferir a próxima coleta e a restauração com o prazo local preservado.

## Fase 13 · Route in Real Time e relatórios do painel NOC

- [ ] Abrir um perfil da versão 1.15.0. Conferir as medições antigas e novas em **Histórico → RRT** e o título **RRT · Route in Real Time** na tela e nas exportações. Validar o atalho independente de Traceroute.
- [ ] Comparar **Painel NOC → Relatório** para todos os equipamentos e para apenas um, nos três períodos. Conferir a meta e a cobertura com e sem tempo observado.
- [ ] Confirmar no laboratório que o MTTR inclui somente recuperações observadas e que uma falha simultânea de serviço não duplica a indisponibilidade ICMP.
- [ ] Exportar PDF, CSV e TXT com a coleta ativa. Verificar o recorte fixo, os nomes, as horas em UTC, os eventos, a gravação em pasta escolhida e a ausência do campo de endereço.
- [ ] Reabrir o relatório, conferir a atualização e testar o fluxo de velocidade em um clique.

## Fase 12 · Alertas, disponibilidade e incidentes

- [ ] Abrir o perfil da versão 1.14.0 e verificar a lista de equipamentos sem iniciar tráfego. Conferir o Teste de velocidade em um clique.
- [ ] Em **Painel NOC → Alertas**, alterar os limites, reiniciar a suíte e confirmar que só as regras persistem. Manter as notificações do sistema desligadas até a opção explícita do usuário.
- [ ] Em laboratório autorizado, usar um serviço de teste local com ICMP disponível. Confirmar que uma falha desse serviço reduz apenas o indicador de serviços e gera um único incidente até a recuperação.
- [ ] Testar latência alta sustentada e perdas isoladas. Conferir as fases de abertura e recuperação e a ausência de repetições. Interromper uma coleta e conferir **Sem confirmação**.
- [ ] Comparar períodos e equipamentos, abrir **Incidentes**, filtrar por tipo e estado e conferir o conteúdo copiado. Testar bandeja disponível e indisponível.
- [ ] Verificar uma cópia NDSB 1 e criar uma nova NDSB 2 com incidentes. Restaurar em perfil de laboratório e conferir os limites e os eventos.

## Continuidade entre fases

Ao concluir cada fase, entregar a Igor um novo prompt de continuidade em Markdown. Manter as edições anteriores e identificar a fase e a versão no nome. Incluir o pedido original, as decisões preservadas, o resumo cumulativo, a branch e o commit, as mudanças, os testes com evidências, os limites conhecidos, a homologação pendente e os próximos passos. Separar o que foi testado automaticamente do que Igor confirmou. Atualizar o estado no próximo prompt após a homologação. Excluir senhas, tokens, IPs e dados privados. O prompt é uma documentação separada do arquivo de backup do aplicativo.

## Fase 11 · Segurança e recuperação do perfil

- [ ] Criar um backup com perfis de teste na versão 1.14.0 para Windows e Linux. Verificar a abertura entre os sistemas, a data, os totais e o estado do IP público. Usar apenas dados de laboratório.
- [ ] Conferir a recusa de senha incorreta e arquivo alterado. Fechar a prévia e recusar a confirmação para verificar que os registros foram mantidos.
- [ ] Restaurar em um perfil de homologação. Conferir a pasta de relatórios da máquina de destino, os serviços, as séries e o histórico de velocidade. Restaurar a cópia anterior para desfazer.
- [ ] Abrir a suíte em duas janelas da versão atual. Conferir que a suíte impede a restauração enquanto a outra instância permanece aberta.
- [ ] Ao atualizar pacotes, conferir as versões diretas, os avisos dos mantenedores e as dependências transitivas. O comando `pip check` verifica compatibilidade, sem auditar vulnerabilidades.

## Compatibilidade dos servidores

A seleção automática da 1.13.2 foi aprovada em campo. A 1.14.0 mantém esse fluxo por padrão. Os itens abaixo são verificações de regressão.

- [ ] Reabrir o perfil da 1.13.2. Conferir se o histórico e o método manual foram preservados e se **Iniciar teste** funciona sem escolher servidor ou protocolo.
- [ ] Conferir em **Diagnóstico** a cidade estimada, a quantidade de servidores locais, as portas dos candidatos recusados e o destino usado. Repetir com a primeira lista sem a cidade e com o serviço de localização indisponível.
- [ ] Simular certificado com nome incorreto, recusa de conexão, resposta incompleta e envio rejeitado. Conferir a troca automática de candidato e a alternativa da Cloudflare em TCP 443. Verificar que o modo manual mantém o ID escolhido.
- [ ] Conferir que só uma medição válida entra no histórico e que as amostras ficam fora dos Mbps. Verificar a separação da série da Cloudflare.
- [ ] Em campo, alternar três medições da suíte e do site na mesma rede e conferir servidores, métodos e medianas. Registrar diferenças de rota.
- [ ] Escolher uma medição anterior em **Comparar → Usar este servidor**. Verificar o ID, a cidade e o provedor antes de medir. Confirmar que a seleção por si só não inicia um teste.
- [ ] No mesmo servidor, alternar entre Clássico e Paralelo. Conferir os volumes e o pico de requisições em **Detalhes** e na cópia das medições. Confirmar a separação das séries e a persistência do método após reabrir.

- [ ] Reabrir uma medição salva e usar **Fixar ID**. Confirmar que a busca preserva o número exato, inclusive ao atualizar o catálogo. Verificar o aviso para um ID ausente.
- [ ] Usar **Verificar HTTPS** e conferir se as duas amostras aparecem em **Diagnóstico** sem nova medição no histórico ou na mediana. Repetir no mesmo ID após uma falha controlada.
- [ ] Conferir a distinção entre a tentativa atual e os mostradores anteriores. Verificar se a cópia do diagnóstico omite endereços, URLs e respostas brutas.
- [ ] Comparar uma execução em Automático com a seleção manual. Testar cancelamento, proxy e indisponibilidade do primeiro candidato em ambiente controlado.

## Validação em campo

- [ ] Abrir o aplicativo em uma pasta nova, conferir o ícone, a versão, o redimensionamento e o acesso a cada tela em 100% e 125% de escala.
- [ ] Alternar entre cabo e Wi-Fi, validar o nome da interface e a reinicialização dos gráficos e das séries. Desabilitar o IP público e reabrir o aplicativo.
- [ ] Consultar Ping, Traceroute, DNS, RRT e Wi-Fi em ambiente autorizado. Conferir as permissões de localização no Windows e o NetworkManager no Linux. Testar Caminho TCP apenas no Windows.
- [ ] Abrir uma cópia do perfil da versão 1.13.2 e conferir os cadastros, as preferências e a última velocidade salva. Verificar se a mediana começa vazia.
- [ ] Definir a Área de Trabalho para relatórios, fechar e reabrir. Conferir o destino do PDF, TXT e CSV. Verificar que as preferências e os bancos continuam na pasta do perfil.
- [ ] Consultar o Histórico e filtrar por ferramenta. Testar desativação do diário, reabertura e limpeza em um perfil de teste.
- [ ] Verificar a meta de SLA com e sem amostras, os três períodos e a seleção de um equipamento. Alternar tela cheia com F11 e sair com Esc. Reabrir no painel sem disparar coletas.
- [ ] Validar um serviço autorizado HTTP, HTTPS com nome e certificado válidos e TCP. Conferir que o indicador de serviço continua independente de ICMP.
- [ ] Em Equipamentos, cadastrar dois destinos de teste autorizados. Conferir a recusa de endereço repetido. Iniciar o monitor e trocar de tela. Verificar a indicação no menu e parar durante a coleta.
- [ ] Em laboratório, testar uma perda isolada e depois três perdas consecutivas. Conferir no Windows uma notificação de interrupção e outra de recuperação com os alertas habilitados. Conferir os avisos na tela com a bandeja indisponível.
- [ ] Reabrir a suíte e verificar a persistência do cadastro sem início automático. Comparar o histórico individual e consolidado nos três formatos. Remover somente um cadastro de teste e conferir a preservação do outro.
- [ ] Em Conectividade, verificar uma rodada e iniciar o monitor. Selecionar uma coluna, comparar o resumo, retornar à rodada mais recente e parar. Conferir se o resumo não contém IPs locais.
- [ ] Conferir a rota indicada com e sem VPN. Em uma rede de teste, comparar gateway com ICMP filtrado, indisponibilidade de um destino TCP e falha de DNS. Validar o cancelamento e a troca de rede.
- [ ] Realizar a [comparação com o Speedtest.net](README.md#como-comparar-com-o-speedtestnet) e registrar CPU, VPN, servidor e horário. Comparar as medianas de três rodadas, uma por vez. Usar o botão de cópia para registrar as amostras de latência.
- [ ] Comparar o clássico e o paralelo com quatro conexões. Repetir com oito somente se houver franquia suficiente. Verificar os volumes, os tempos e o ID do servidor. Um teste paralelo pode consumir cerca de 2 GB.
- [ ] Comparar as medianas com o plano e as três medições do site. Conferir a recusa de IDs diferentes, o aviso de ID ausente e a seleção de uma medição pelo gráfico. Exportar PDF, TXT e CSV. Conferir horários, campos ausentes e preservação do perfil.
- [ ] Repetir a medição com ICMP indisponível e conferir a ausência de valores artificiais. Cancelar durante download e upload e verificar se o último resultado válido permanece visível.
- [ ] Repetir as três rodadas com e sem reutilização de conexões HTTPS. Registrar o modo efetivo e comparar as duas séries separadamente. Uma redução no número de conexões não garante aumento de Mbps.
- [ ] Ativar o monitor, verificar os pontos com o mouse e conferir se uma perda isolada difere de uma queda persistente. Validar contagem única por interrupção, recuperação, parada do monitor e encerramento da janela durante o teste.
- [ ] Abrir o histórico durante a coleta e após reiniciar. Conferir o tempo observado, a disponibilidade e a duração de cada queda. Simular uma suspensão e uma interrupção de coleta, sem presumir reconexão.
- [ ] Conferir a mesma sessão em PDF, CSV e TXT com horários em UTC. Desativar o armazenamento de novas sessões e conferir a preservação das anteriores.
- [ ] Conferir os relatórios, o histórico e a persistência das configurações após reiniciar.
- [ ] Em um perfil de teste, recusar a redução dos prazos e conferir que os dados continuam disponíveis. Repetir com confirmação e verificar a remoção apenas dos registros expirados. Salvar um teste resumido e confirmar a ausência do destino no diário.
- [ ] Desativar a gravação de velocidade e fazer um teste. Verificar o resultado na sessão e reabrir para confirmar que o teste ficou fora do banco. Conferir a limpeza separada da velocidade.
- [ ] Validar a atualização manual no Windows e no Linux com uma publicação controlada. Cancelar uma transferência, repetir o download e comparar os pacotes com o manifesto.

## Caminho proposto até a versão estável

As fases a seguir são uma proposta. Os itens desmarcados das fases anteriores são roteiros de homologação. Consolidar os que ainda não foram confirmados em campo antes de abrir novas frentes.

### Pendências de campo da Fase 17

- [ ] Testar Windows e Linux em rede autorizada. Comparar cabo e Wi-Fi, gateway e internet, troca de interface e o cliente iPerf3 em dois computadores. Registrar diferenças com os mesmos parâmetros, sem confundir taxa do enlace e vazão.
- [ ] Rever o NOC com incidentes, alertas, comparativos, cobertura, horários e privacidade. Verificar as demais ferramentas, inclusive o RRT e o Speed Test automático em Marília. Confirmar interface em 1024 × 600 e alta escala.
- [ ] Transportar backups de teste entre Windows e Linux, recuperar uma cópia, verificar os bancos, medir o tempo de restauração e testar retenção e relatórios. Tratar os defeitos encontrados. A saída esperada é uma matriz com evidências e pendências classificadas.

### Critérios de saída da Fase 18

- [ ] Revisar dependências, licenças, subprocessos, privacidade, limites de recursos e cancelamento. Avaliar os avisos do empacotamento em instalações limpas.
- [x] Igor exigiu assinatura independente na Fase 19. A chave pública foi incorporada na Fase 20, RC4.
- [ ] Ensaiar a atualização controlada nas duas plataformas, com autorização para o canal de teste, verificando download, interrupção, manifesto, pacote incorreto e retorno à versão anterior. Corrigir falhas e validar novamente. Registrar a versão candidata e seus riscos residuais.

### Fase 19 · Publicação e verificação final

- [ ] Revisar a diferença acumulada em relação à branch principal, consolidar a versão aprovada, preparar notas, guia de instalação e plano de retorno. Validar os artefatos do commit aprovado em ambiente limpo.
- [ ] Com autorização de Igor, integrar o código e criar a tag de distribuição. Conferir a release pública, downloads, SHA-256, atualização a partir da versão anterior e preservação do perfil. Encerrar com o prompt de backup e a relação de limitações conhecidas.

### Evoluções opcionais

- Avaliar IA assistiva com controle de dados, recomendações específicas para o sistema e revisão humana.
- Avaliar retenção própria para incidentes, caso o volume observado justifique. Preservar os incidentes existentes por padrão.
