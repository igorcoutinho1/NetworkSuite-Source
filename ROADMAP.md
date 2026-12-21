# Homologação da versão 1.13.2

## Validação reproduzível

- Execute `python tests/verificar_suite.py .` para os 56 critérios de regressão. A opção `--json` gera resultados por critério.
- Execute `python -m unittest discover -s tests -p "test_*.py"` para verificar medições sob carga, privacidade, compatibilidade do histórico, ferramentas nativas e mudança de interface.
- A simulação usa dados conhecidos para verificar cálculos e falhas. A velocidade da conexão e a disponibilidade externa dos servidores exigem medições em campo.
- Os fluxos de homologação em branches `fase-*` compilam e abrem o pacote no Windows e no Linux. A verificação de loopback usa Equipamentos, Ping e Traceroute com 127.0.0.1. A matriz Linux verifica o mesmo arquivo em contêineres do Ubuntu 24.04, Debian 13 e Fedora 43.

## Compatibilidade dos servidores

- [ ] Reabrir o perfil da 1.13.1. Conferir se o histórico e o método manual foram preservados e se **Iniciar teste** funciona sem escolher servidor ou protocolo.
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
- [ ] Consultar Ping, Traceroute, DNS, MTR e Wi-Fi em ambiente autorizado. Conferir as permissões de localização no Windows e o NetworkManager no Linux. Testar Caminho TCP apenas no Windows.
- [ ] Abrir uma cópia do perfil da versão 1.13.0 e conferir os cadastros, as preferências e a última velocidade salva. Verificar se a mediana começa vazia.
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

## Próximas entregas

1. Avaliar a compatibilidade e a variação do motor paralelo em medições de campo antes de alterar o método padrão.
2. Avaliar assinatura independente dos pacotes, revisão das dependências e backup local criptografado.
3. Avaliar orientações assistidas após a estabilização e limitar as recomendações ao sistema operacional detectado.
