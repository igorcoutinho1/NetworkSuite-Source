# Network Diagnostic Suite

Aplicativo de diagnóstico de redes para Windows e Linux x86-64, desenvolvido por Igor Coutinho em Python e PySide6. Esta revisão prepara a versão 2.0.0. As [versões publicadas](https://github.com/igorcoutinho1/Network-Diagnostic-Suite/releases) ficam em um repositório separado.

## Fase 24 · Instalação e atualização

O aplicativo exibe **v2.0.0** no título e em **Sobre**. Os arquivos gerados em branches são ensaios. Para instalar, use a distribuição assinada do canal público e confira o [guia de instalação e retorno](DISTRIBUICAO.md). Enquanto a v2.0.0 não estiver disponível nesse canal, preserve sua cópia atual.

- **Usuários da v1.3.0** devem guardar a pasta antiga e verificar a primeira instalação assinada por um canal independente. Não descarte os dados antigos ao abrir a nova versão.
- **Usuários da RC5** podem consultar **Sobre → Verificar atualizações** depois da publicação. A suíte verifica os dois pacotes e oferece o download da plataforma em uso. Feche a versão anterior antes de trocar o programa.
- **Usuários da estável** só recebem a oferta se houver uma versão assinada mais recente.

## Cópia de referência para homologação

A referência dos testes de campo é a [RC5 da Fase 21](https://github.com/igorcoutinho1/NetworkSuite-Source/commit/fd2a0e70119819a722e2fbd68efa168ed6c09183). Quem já verificou essa cópia pode continuar com ela. Cada compilação posterior tem seus próprios hashes.

O fluxo **Validar distribuição** reúne os testes de Windows, Linux e transporte do perfil. A última etapa confere os dois executáveis, cruza as bibliotecas e os avisos e guarda o artefato `revisao-de-distribuicao`. A execução em uma branch de teste não usa credenciais de publicação nem produz uma versão para assinatura. Consulte a [conferência dos pacotes](DISTRIBUICAO.md#conferir-os-pacotes-em-conjunto) e os [pré-requisitos da versão estável](DISTRIBUICAO.md#preparar-o-repositório).

## Antes de testar

Se você usa um clone antigo, guarde uma cópia particular do histórico, das preferências e dos relatórios antes de trocar de branch. A versão 2.0.0 reutiliza o perfil das versões 1.9.0 a 1.21.0. Antes de testar, crie uma cópia na versão anterior se precisar voltar a ela. Os arquivos de clones antigos que estão fora do perfil permanecem no local original. A alternativa mais simples é descompactar o código da versão de teste em uma pasta nova.

O executável pode ser aberto sem instalar Python. Para executar o código-fonte no PowerShell, use Python 3.14 para reproduzir a compilação Windows e abra a pasta que contém `main.py`.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Diagnósticos

- **Visão geral** acompanha o tráfego recebido e enviado pela interface da rota IPv4 ativa. Os gráficos cobrem os últimos 60 segundos. O volume inclui os demais programas abertos na máquina.
- **Painel NOC** compara a disponibilidade observada com a meta de SLA e reúne as interrupções e os resultados dos serviços.
- **Histórico** reúne testes recentes por ferramenta e dá acesso às sessões de estabilidade e aos registros dos equipamentos.
- **Conectividade** verifica o gateway, duas conexões TCP externas e uma consulta DNS em paralelo.
- **Equipamentos** monitora a resposta ICMP dos endereços cadastrados e registra interrupções por equipamento.
- **Ping, Traceroute e Consulta DNS** verificam respostas, saltos da rota e resolução de nomes.
- **RRT · Route in Real Time** acompanha latência, perda e jitter por salto. Use **Iniciar** e **Parar** para controlar a coleta. A ausência de resposta em um salto intermediário pode ocorrer com o destino final acessível. No Histórico, as medições de versões anteriores aparecem no filtro **RRT** sem reescrever os registros originais. A ferramenta Traceroute permanece separada.
- **Teste de velocidade** mede as transferências em Mbps e mostra o servidor, a latência ICMP, o jitter e a perda. O teste pode consumir muitos dados.
- **Rede local** mede envio e recebimento entre dois computadores com o iPerf3 opcional.
- **Wi-Fi** mostra a conexão ativa informada pelo NetworkManager no Linux ou pelo serviço WLAN no Windows. Confira a permissão de localização do sistema se o Windows restringir a consulta.
- **Portas TCP e Caminho TCP** destinam-se a redes onde você tem autorização para fazer diagnósticos. Caminho TCP está disponível apenas no Windows e pode exigir privilégios adicionais. Um tempo esgotado isolado não determina a causa.
- As telas com **Exportar** oferecem TXT, CSV e PDF. Confira os dados da rede antes de compartilhar um arquivo.

## Rede local com iPerf3

Use esta tela para comparar o caminho até outro computador da sua rede. Para avaliar o Wi-Fi, deixe o servidor no cabo e repita a medição com o mesmo cliente perto do roteador e no local de lentidão. Depois, faça um teste com os dois computadores no cabo. Mantenha o servidor, a duração, o número de fluxos e a taxa alvo iguais.

### Preparação

- O iPerf3 é opcional e separado do executável da suíte. Não há download automático. Use instalações atuais e de confiança do **iPerf3** nos dois computadores. O iPerf2 tem protocolo diferente.
- Ubuntu e Debian oferecem o pacote `iperf3`. No Fedora, procure o pacote com o mesmo nome. O cliente procura `/usr/bin/iperf3` e `/usr/local/bin/iperf3`. Em **Configurar iPerf3** é possível selecionar outra instalação.
- No Windows, a suíte procura `%ProgramFiles%\iperf3\iperf3.exe` ou aceita a seleção de `iperf3.exe` em **Configurar iPerf3**. Mantenha as DLLs da distribuição junto ao executável. A ESnet não oferece suporte oficial ao Windows nem fornece binários próprios. Use uma distribuição aprovada pela sua organização. O caminho selecionado vale apenas para a sessão.
- A suíte não inclui código nem binários de terceiros do iPerf3. Consulte a [licença do projeto](https://github.com/esnet/iperf/blob/master/LICENSE), as [opções de instalação](https://software.es.net/iperf/obtaining.html), a [FAQ de compatibilidade](https://software.es.net/iperf/faq.html) e o [manual](https://software.es.net/iperf/invoking.html).

### Execução

1. Em uma rede autorizada, escolha um segundo computador. Se já existe um servidor iPerf3 autorizado, use o IPv4 e a porta dele. Caso contrário, abra o terminal no outro computador e execute `iperf3 -s -p 5201`. Esse processo aceita conexões de teste enquanto estiver ativo. Restrinja o acesso à rede de teste autorizada e encerre com Ctrl+C após a medição. A suíte não abre portas no firewall nem inicia o servidor.
2. Em **Rede local**, preencha o IPv4 privado do servidor e a mesma porta TCP. A tela aceita os blocos 10.0.0.0/8, 172.16.0.0/12 e 192.168.0.0/16. Não há busca de máquinas. Endereços privados também podem ser roteados por VPN. Confira a interface usada no resultado.
3. Escolha 5, 10 ou 20 segundos por sentido, com um ou quatro fluxos. **Sem limite** busca a capacidade disponível e pode ocupar o enlace. A estimativa antes de iniciar usa 1.000 Mbps como exemplo ou a taxa alvo de 100, 250, 500 ou 1.000 Mbps escolhida. A taxa é dividida entre os fluxos e pode oscilar. Não há cota rígida de bytes. Por exemplo, 5 segundos por sentido a 100 Mbps correspondem a cerca de 125 MB de dados, fora os cabeçalhos.
4. Clique em **Iniciar teste**. O cliente envia primeiro e recebe depois em modo reverso. A suíte impede o teste de velocidade da internet em paralelo. Uma mudança detectada na interface ou no endereço de origem, uma falha ou o cancelamento impede a gravação da sessão como concluída. A origem é vinculada em cada etapa e verificada nos limites das medições.
5. Leia a média reportada pelo receptor em cada sentido. O gráfico sobrepõe os intervalos das duas etapas, observados no cliente. Ele é atualizado ao fim de cada sentido. Retransmissões TCP aparecem quando disponíveis. Um traço indica ausência do indicador. O teste mede o caminho completo entre as máquinas, sujeito aos limites do servidor, cliente, interfaces e demais tráfegos.

O histórico segue a configuração do diário e omite IPs, porta e nome da interface. A exportação em PDF, CSV e TXT também os oculta por padrão. Para incluí-los no arquivo, desmarque **Ocultar identificadores**. Revise os dados antes de compartilhá-los. Ao mudar servidor, porta, tempo, fluxos ou limite depois da medição, o gráfico mantém os dados anteriores. Para exportar, volte aos parâmetros usados ou faça outro teste. A medição de internet em um clique permanece independente.

## Qualidade do Wi-Fi

Em **Wi-Fi → Testar qualidade**, mantenha os 60 segundos ou escolha **Contínuo**. Para comparar dois ambientes, faça uma sessão perto do roteador e outra onde sente lentidão. Observe o sinal, a média até o roteador, o jitter e a perda local. No gráfico, a linha turquesa mostra o roteador e a lilás mostra a internet. Cada × indica um ping sem resposta. Os indicadores de internet ficam abaixo do gráfico.

- A cada dois segundos, quando possível, o aplicativo verifica a rota IPv4, envia ping ao gateway e a 8.8.8.8 pela interface Wi-Fi e confere novamente a rota. Se a rota inicial usar cabo ou VPN, o teste pode ficar indisponível. Trocas detectadas de rede, endereço ou gateway suspendem a coleta até a conexão inicial retornar. Confira **Eventos**. Uma pausa indica falta de leitura confiável.
- Com dois adaptadores Wi-Fi conectados, a leitura prioriza o que tem a rota IPv4 ativa. Em pausas de coleta, a aba do rádio informa o motivo. Os totais de falhas e consultas DNS inconclusivas aparecem no relatório, mesmo quando o último DNS voltou a responder.
- Quando o ping externo falha, o aplicativo tenta uma conexão TCP 443 ao mesmo destino. Se o TCP responde, o ICMP pode estar limitado. A ausência de resposta dos dois testes a um único destino também pode ter outras causas. A consulta de example.com usa o resolvedor do sistema a cada dez segundos ou mais e pode seguir outro caminho.
- Perda = pings sem resposta divididos pelas tentativas conclusivas. Jitter = média das diferenças absolutas entre tempos de resposta consecutivos, interrompida a cada falha ou lacuna. O resumo destaca respostas acima de 30 ms no roteador ou 100 ms no destino externo. Esses limites são referências de triagem.
- **Atualizar rádio** consulta o adaptador sem iniciar um novo teste de rede. Conforme o driver, veja padrão, canal, largura, frequência, autenticação e taxas do enlace. O Windows pode estimar o RSSI pelo percentual de sinal. No Linux, o utilitário opcional `iw` complementa os dados do `nmcli`. Para medir download e upload, use **Teste de velocidade**.
- As médias incluem a sessão inteira. O gráfico e os arquivos incluem até 120 amostras e a lista de eventos mantém as últimas 30 mudanças. Exporte o resultado antes de iniciar outro teste ou atualizar o rádio. PDF, CSV e TXT omitem SSID, nome do adaptador, endereço físico e IP local por padrão. Desmarque **Ocultar identificadores** apenas se quiser incluí-los no arquivo.

## Dados e relatórios

Para avaliar os prazos antes de salvar, altere as opções em **Configurações → Histórico e privacidade** e abra **Armazenamento**. A prévia lê os bancos locais e conta registros fora do prazo naquele momento. Ela considera a idade dos registros. Limites de quantidade, exclusões manuais, relatórios e backups ficam fora dessa projeção. A prévia não apaga dados. Volte à aba de privacidade para aplicar os prazos. O NOC expira medições na próxima coleta e preserva os incidentes.


Em **Histórico → Pasta de dados**, abra o perfil local da suíte. No Windows, em geral fica em `%LOCALAPPDATA%\NetworkDiagnosticSuite`. No Linux, fica em `$XDG_DATA_HOME/NetworkDiagnosticSuite` ou `~/.local/share/NetworkDiagnosticSuite`. O perfil continua disponível quando o executável muda de pasta. Cada usuário do sistema tem seu próprio perfil.

| Arquivo do perfil | Conteúdo e retenção |
| --- | --- |
| `settings.json` | Preferências da suíte, destino de exportação, meta de SLA, período e tela inicial. |
| `database/checks.sqlite` | Até 200 testes e 60 rodadas de conectividade. Escolha 1, 7, 30 ou 90 dias. O padrão é 30 dias. |
| `database/history.sqlite` | Velocidade e latência por fase. A consulta exibe as últimas 200 medições. O padrão é sem limite de prazo. As outras opções são 7, 30, 90 ou 365 dias. |
| `database/stability.sqlite` | Sessões do monitor de estabilidade, conforme a preferência em **Teste de velocidade → Ajustes**. |
| `database/devices.sqlite` | Cadastros, serviços, resumos e interrupções. O painel lê séries por minuto de até sete dias. Uma rodada nova descarta os pontos com mais de 8 dias por padrão. Para comparar duas semanas, escolha 15 dias. |

O diário guarda o resumo e até as últimas 50 linhas por execução de Ping, Traceroute, RRT, Consulta DNS e Caminho TCP, com limite de 24 mil caracteres. Esses resultados podem conter endereços IP, nomes internos e respostas DNS. Wi-Fi guarda o resumo e, conforme a preferência, métricas e mudanças de estado sem SSID, MAC ou IP. Portas TCP guarda o total e o estado da operação. As rodadas de Conectividade omitem gateway, interface e endereço local.

### Backup local com senha

1. Salve as preferências desejadas. Em **Configurações → Backup local**, escolha **Criar backup**. O local sugerido é a subpasta `backups` do perfil. A suíte usa outro nome a cada cópia e recusa gravar sobre um arquivo existente.
2. Digite e confirme uma senha de 12 a 256 caracteres. Guarde a senha separadamente. Não existe recuperação de senha. Aguarde **Backup verificado**. A suíte lê o arquivo gravado e reconstrói as tabelas em memória para conferir o conteúdo.
3. Para conferir uma cópia sem alterar o perfil, escolha **Verificar ou restaurar**, abra o arquivo `.ndsbak` e informe a senha. Confira a versão de origem, data, quantidades e preferência do IP público. Clique em **Fechar** para sair sem aplicar.
4. Para restaurar, feche as outras instâncias, inclusive versões anteriores. Escolha **Restaurar e fechar** e confirme a substituição. A suíte encerra as tarefas em andamento, confere novamente o arquivo e cria uma cópia verificada do perfil atual em `backups/Antes-de-restaurar-*.ndsbak`. Essa cópia usa a mesma senha do backup escolhido. Se ela falhar, a troca é cancelada.
5. Reabra a suíte. A restauração substitui as preferências e os quatro bancos do perfil. Os prazos de retenção restaurados voltam a valer. Para desfazer, restaure a cópia anterior pelo mesmo caminho.

O backup contém os registros já gravados de verificações, velocidade, estabilidade, equipamentos e painel NOC. Cada banco é lido em sua própria transação. Encerre as coletas antes de criar a cópia se precisar incluir a última rodada. A pasta de exportação do computador de destino é preservada. Relatórios, logs e outras cópias não entram no arquivo. Os backups ficam fora da limpeza dos históricos e podem guardar dados de rede antigos. Mantenha uma cópia também em outra unidade sob seu controle.

A versão 2.0.0 lê NDSB 1, criado na versão 1.14.0, e grava NDSB 2 com as regras e os incidentes do NOC. A versão 1.14.0 não abre as novas cópias. O formato usa AES-256-GCM e Argon2id com 64 MiB, três passagens, quatro vias e salt aleatório de 16 bytes. O limite é 128 MiB de dados serializados e 4 MiB por registro. A proteção se aplica ao arquivo de backup. O perfil em uso e os arquivos temporários da restauração no diretório do usuário são locais e não recebem essa criptografia. A suíte reconstrói os bancos com seu próprio esquema. Se o processo parar no meio da troca, abra a mesma versão novamente para recuperar o perfil antes de iniciar a coleta.

### Como controlar o histórico

Em **Configurações → Histórico e privacidade**, você pode alterar os prazos, interromper a gravação do diário ou desativar a gravação dos próximos testes de velocidade. Cada opção controla também a recuperação automática na tela correspondente. O histórico salvo continua acessível até ser apagado ou expirar.

- **Salvar apenas o resumo** omite o destino e as linhas dos próximos testes de Ping, Traceroute, DNS, RRT e Caminho TCP no diário. As informações na tela e nos relatórios continuam completas. O ajuste preserva os registros anteriores.
- **Salvar configurações** pede confirmação antes de reduzir um prazo. Se você confirmar, o aplicativo excluirá também os dados antigos que já ultrapassaram esse prazo. A limpeza automática do diário e da velocidade ocorre ao abrir, aplicar as preferências ou gravar resultados. Para as séries do NOC, a limpeza ocorre na próxima coleta. A restauração de um backup respeita o prazo do NOC no computador de destino.
- Em **Histórico**, selecione uma ferramenta para limpar só os registros dela. O filtro **RRT** inclui as medições antigas de MTR. A opção **Todas as ferramentas → Limpar verificações** exclui o diário inteiro, inclusive as rodadas de conectividade. Os relatórios exportados ficam preservados. Para apagar apenas as medições de velocidade, filtre por **Teste de velocidade** e escolha **Limpar velocidade**. A confirmação abrange todas as medições e latências salvas, inclusive as anteriores às 200 exibidas.
- Essas duas limpezas preservam o cadastro de equipamentos, as sessões de estabilidade e os arquivos exportados. Os dados locais não têm criptografia própria.

A tela de velocidade indica a data da última medição salva ao abrir. Os valores recuperados ficam fora da mediana das novas rodadas. As preferências de rede são respeitadas e os monitores só começam após uma ação do usuário.

Para exportar, abra **Configurações → Geral → Pasta dos relatórios** e escolha **Área de Trabalho** ou **Escolher pasta**. Clique em **Salvar configurações**. As exportações de tabelas usam esse diretório. Os relatórios de estabilidade e equipamentos permitem confirmar o nome e o destino de cada PDF, TXT ou CSV. Alterar esse caminho mantém o perfil no mesmo lugar.

## Painel NOC

1. Cadastre os alvos em **Equipamentos**. Em **Painel NOC**, use **Configurar serviço** com o monitor parado para associar um serviço autorizado a cada equipamento, se desejar.
2. Clique em **Iniciar monitor**. As telas Equipamentos e Painel NOC compartilham a mesma coleta. Há até seis operações simultâneas. Cada rodada verifica o ICMP e o serviço escolhido, se houver.
3. Selecione **Última hora**, **Últimas 24 h** ou **Últimos 7 dias**. Clique em uma linha para filtrar os gráficos e a meta por equipamento. Volte a **Todos os equipamentos** para consolidar. A tabela ordena as interrupções de toda a lista, com desempate pelo tempo sem resposta.
4. Use F11 para alternar a tela cheia e Esc para sair. A preferência **Abrir no painel NOC** restaura o painel com as séries anteriores sem iniciar tráfego de monitoramento.

A meta inicial é de 99,90% e pode ser alterada no painel. O cálculo usa o tempo observado em ICMP. O total soma os períodos dos equipamentos selecionados e pode exceder a duração da janela. A latência média é ponderada pelo número de respostas. Os pontos representam 1 minuto, 15 minutos ou 2 horas conforme a janela, com o último minuto em curso. O painel atribui os intervalos à rodada em que foram contabilizados, incluindo a confirmação retroativa de perdas. As lacunas ficam sem linha. O indicador é uma referência operacional e depende da cobertura da coleta e dos filtros ICMP.

Um serviço TCP abre a conexão e fecha sem enviar dados. HTTP e HTTPS enviam `HEAD /` sem credenciais, cookies ou redirecionamentos. Uma resposta de 200 a 399 é considerada bem-sucedida. HTTPS exige certificado válido para o nome cadastrado. Um servidor pode rejeitar HEAD mesmo quando aceita GET. Aponte para o nome de serviço correto e confira o resultado separadamente do ICMP. O tempo do serviço e o resultado mais recente aparecem na tabela. Passe o mouse para consultar os totais. Trocar o serviço exclui os pontos anteriores daquele serviço. Os resumos e incidentes ICMP permanecem.

### Alertas e incidentes

Em **Painel NOC → Alertas**, ajuste os limites com o monitor parado. As regras valem para todos os equipamentos cadastrados e permanecem no perfil. A opção de exibir alertas do sistema vale apenas para a sessão e é compartilhada com a tela Equipamentos. O painel funciona também sem bandeja.

| Incidente | Confirmação padrão | Recuperação observada |
| --- | --- | --- |
| Perda ICMP | 3 perdas consecutivas | Primeira resposta ICMP |
| Latência alta | 3 respostas consecutivas acima de 100 ms | Primeira resposta no limite ou abaixo dele |
| Serviço | 3 falhas consecutivas na verificação configurada | Primeira verificação bem-sucedida |

Cada contagem aceita de 2 a 10 amostras. O limite de latência aceita de 5 a 5.000 ms. As três regras usam a mesma rodada já solicitada no monitor. A contagem começa na primeira ocorrência. Há um aviso na confirmação e outro na recuperação. A duração vai até a última amostra registrada. Pausas superiores a 20 segundos, mudanças bruscas de relógio ou resultados inconclusivos interrompem a sequência afetada. Sem uma recuperação observada, o histórico mostra **Sem confirmação**. Parar a coleta encerra a observação.

O indicador **Serviços** mostra o total de sucessos dividido pelo total de verificações conclusivas dos serviços atuais no período e no equipamento filtrado. Um traço indica ausência de dados. Uma falha de serviço e uma interrupção ICMP simultâneas são dois incidentes distintos. Apenas a segunda afeta a disponibilidade ICMP.

Em **Incidentes**, confira as ocorrências que coincidem com o período do painel. A janela mostra até 250 registros, priorizando os abertos e depois os mais recentes. Os filtros por tipo e estado atuam nessa lista. Os horários são locais e a duração inclui todo o intervalo observado, mesmo quando começou antes do recorte. **Copiar incidente** inclui o nome de cadastro e omite o campo de endereço. Verifique o nome antes de compartilhar.

Trocar um serviço preserva os incidentes confirmados com o protocolo e a porta originais. Remover o equipamento apaga suas ocorrências e seu histórico. As novas ocorrências ficam em `database/devices.sqlite` sem expiração automática. O relatório de Equipamentos continua dedicado ao ICMP.

### Relatório de disponibilidade e incidentes

Em **Painel NOC**, escolha um equipamento ou todos, o período de 1 hora, 24 horas ou 7 dias e a meta de SLA. Use **Relatório** para conferir o resumo e **Exportar** para escolher o formato e o destino. A prévia mantém as medições do instante de abertura. A coleta em andamento continua. Reabra a janela para atualizar os dados.

- O relatório usa os equipamentos e o período do painel. Inclui todos os incidentes registrados que coincidem com o recorte, inclusive além dos 250 da lista. Os filtros locais da janela de incidentes não se aplicam.
- A disponibilidade ICMP usa a proporção do tempo observado com resposta, comparada à meta antes de arredondar. Sem tempo observado, a meta fica sem avaliação. A cobertura estimada divide o tempo observado pelo intervalo entre o primeiro minuto da janela e a consulta, por equipamento, com teto de 100%. No total, os tempos são somados e as lacunas de coleta reduzem a cobertura.
- O MTTR é o tempo médio de recuperação dos incidentes com retorno confirmado durante o período. Inclui a duração observada desde o início, mesmo que anterior à janela. Eventos em aberto ou sem confirmação ficam fora dessa média. O relatório separa os tipos de incidente. A indisponibilidade usa apenas o tempo ICMP contabilizado na janela.
- O PDF reúne o resumo, o comparativo e os incidentes. O TXT organiza os resultados por seção. No CSV em UTF-8, filtre a coluna **Registro** por Total, Equipamento, Categoria ou Incidente antes de somar valores. Durações numéricas usam segundos, as colunas usam ponto e vírgula e as casas decimais usam vírgula.
- A tela mostra a hora local. Os arquivos usam UTC e omitem o campo de endereço. Os nomes cadastrados e os motivos, que podem incluir protocolo e porta, aparecem nos documentos. Revise o conteúdo antes de compartilhar.

### Comparar períodos

Em **Painel NOC → Relatório → Comparar períodos**, consulte a hora, o dia ou a semana anterior ao período escolhido. A seta vai do valor anterior para o atual. O resumo inclui o minuto em curso. A comparação usa duas janelas consecutivas com 60, 1.440 ou 10.080 minutos completos cada. Clique na linha para ver a variação e a cobertura comum de cada indicador.

| Indicador | Minutos comparados | Sinal de piora |
| --- | --- | --- |
| Disponibilidade ICMP | Observados nos dois períodos, inclusive durante uma queda | Queda de pelo menos 1 ponto percentual |
| Latência ICMP | Com resposta nos dois períodos. A média é ponderada pelas respostas | Aumento de pelo menos 10 ms e 25% ao mesmo tempo |
| Sucesso do serviço | Com verificações conclusivas do mesmo serviço nos dois períodos | Queda de pelo menos 5 pontos percentuais |

Cada minuto é pareado com o minuto correspondente da outra janela. Para ICMP, a cobertura soma o menor tempo observado de cada par, limitado a 60 segundos. Para o serviço, conta os minutos pareados. O mínimo é 80% da duração por indicador. A suíte avalia os valores antes de arredondar.

**Piora** indica que um ou mais limites foram atingidos. **Sem piora** indica que todos os indicadores aplicáveis foram comparados e ficaram abaixo dos limites de variação. **Parcial** indica uma comparação incompleta sem sinal de piora nos dados disponíveis. **Inconclusivo** indica cobertura insuficiente em todos os indicadores aplicáveis. Um serviço sem configuração fica fora da avaliação. Os limites servem para triagem. Uma conexão pode continuar abaixo da meta de SLA mesmo sem piora.

Para comparar duas semanas, use **Configurações → Histórico e privacidade → Medições do NOC → 15 dias** e salve. O prazo padrão de 8 dias permite comparar horas e dias. Ampliar o prazo não recupera medições já removidas. Reduzir exige confirmação e preserva resumos e incidentes. O prazo maior aumenta o tamanho do banco e da cópia local. O limite de 128 MiB por backup serializado permanece.

### Compartilhar um relatório do NOC

Marque **Ocultar identificadores** e confira as três abas antes de exportar. PDF, CSV e TXT substituem nomes e referências por códigos locais ao relatório, omitem os motivos técnicos, protocolos e portas e preservam horários em UTC, tipos, estados e métricas. No CSV, filtre **Registro** por **Comparação** para acessar as variações. As colunas de comparação indicam os dois inícios e o fim exclusivo. Um campo de variação vazio indica que o indicador ficou sem avaliação.

A opção começa desmarcada em cada nova prévia. Ela afeta apenas este relatório. Os dados originais continuam no computador. O programa não envia arquivos. Os horários e o padrão de incidentes ainda podem identificar uma situação conhecida. Revise o conteúdo antes de encaminhar.

### Central de incidentes

Ao alternar a ocultação dos nomes no mesmo relatório, a central mantém o equipamento e a página selecionados. Uma nova consulta reinicia a paginação.

Abra **Painel NOC → Relatório → Incidentes**. O ranking considera todos os incidentes que tocam o período e respeita o filtro de equipamento. A ordem usa o total de incidentes, depois as repetições e os casos em aberto. Compare a coluna de cobertura antes de interpretar a posição. Dois incidentes da mesma categoria no mesmo equipamento contam como uma repetição. As categorias são perda ICMP, latência alta e serviço.

Selecione um equipamento para consultar a linha do tempo em grupos de 50, do mais recente para o mais antigo. Os horários na tela são locais. O filtro de privacidade também cobre a linha do tempo e seus detalhes. O ranking é para consulta no aplicativo. O relatório exporta as ocorrências individuais em UTC.

## Equipamentos

1. Abra **Equipamentos → Cadastrar**. Informe um nome que identifique o equipamento e um IPv4 ou nome DNS autorizado. O limite é de 24 cadastros. Para manter a associação com um equipamento, prefira um IP reservado ou um nome DNS estável.
2. Marque **Alertas do sistema** se quiser receber avisos nesta execução. A opção depende da bandeja e das permissões de notificação do sistema. Cada alerta inclui o nome cadastrado. Escolha nomes que possam aparecer na tela.
3. Clique em **Iniciar monitor**. A suíte envia um ping por equipamento em cada rodada, com até seis consultas em paralelo. As rodadas começam a cada 10 segundos ou ao terminar a anterior, se demorar mais. A marca verde no menu indica coleta ativa. Trocar de tela mantém a coleta. Parar ou fechar o programa encerra o monitor.
4. Em **Histórico e relatórios**, selecione um equipamento ou mantenha **Todos os equipamentos**. O diálogo mostra o histórico acumulado no instante da abertura. Reabra para atualizar. **Exportar** salva o mesmo recorte em PDF, CSV ou TXT, com nomes, endereços e horários em UTC. A tela usa hora local. No CSV, a coluna Tipo separa totais, resumos e interrupções.

### Como ler as medições

A tabela principal mostra a sessão atual. Cada faixa cobre as últimas 30 rodadas, com a mais recente à direita. Verde significa resposta e amarelo identifica perda ainda sem confirmação. Ao alcançar o limite configurado no painel NOC, a faixa marca a interrupção em vermelho desde a primeira perda. O padrão é de três perdas. O monitor avisa na confirmação e quando o destino volta a responder. Alertas simultâneos podem aparecer agrupados. Um firewall pode bloquear ICMP mesmo com o equipamento em funcionamento.

Cinza indica medição inconclusiva, por exemplo quando o nome não resolve ou o utilitário ping está indisponível. Uma pausa superior a 20 segundos, uma mudança brusca do relógio ou uma medição inconclusiva quebra a sequência. **Fim da observação** indica que a coleta terminou ou foi interrompida sem registrar uma resposta de recuperação.

A disponibilidade é a parcela do tempo observado fora das interrupções confirmadas. Intervalos entre uma perda isolada e a próxima resposta, pausas e períodos inconclusivos ficam fora do cálculo. Sem tempo suficiente, a tela mostra um traço. O consolidado soma os tempos dos equipamentos antes de calcular a porcentagem. A latência média considera apenas respostas recebidas.

Os cadastros, resumos e interrupções ficam em `database/devices.sqlite` no perfil local, sem criptografia própria ou exclusão automática. Cada rodada completa é salva em uma única transação. A preferência do histórico do teste de velocidade é independente. Para apagar um equipamento e seu histórico, pare o monitor, selecione a linha, clique em **Remover** e confirme. Os relatórios já exportados permanecem nos destinos escolhidos.

## Conectividade

Abra **Conectividade** e escolha **Verificar agora** para uma rodada ou **Monitorar a cada 5 s** para repetir. A tela não inicia consultas ao abrir. As rodadas não se sobrepõem. A marca verde no menu indica que o monitor continua ativo mesmo ao trocar de tela. Clique em **Parar** para encerrar.

| Verificação | O que a suíte mede |
| --- | --- |
| Gateway | Ping de uma tentativa no próximo salto da rota IPv4 para 8.8.8.8. Uma rota direta ou sem gateway identificado fica inconclusiva. |
| Internet 1 e 2 | Tempo de abertura de uma conexão TCP na porta 443 de 8.8.8.8 e 1.1.1.1. O teste fecha os sockets sem enviar requisições HTTP. |
| DNS | Consulta do registro A de `example.com.` pelos servidores identificados pelo dnspython na configuração local. A busca por sufixos fica desativada. |

Os tempos correspondem a operações diferentes. Uma conexão TCP bem-sucedida confirma acesso àquele destino e porta. O navegador pode usar um proxy ou DNS seguro diferente. Uma VPN ou uma segunda interface pode alterar o caminho de cada destino. A suíte verifica a rota de referência antes e depois de cada rodada. Se detectar uma troca, descarta as medições dessa rodada e marca a coluna como inconclusiva.

- **Só o DNS falhou.** Abra **Consulta DNS** pelo atalho e confira outro nome com o mesmo resolvedor. O atalho não dispara uma nova consulta.
- **O gateway não respondeu, mas os destinos externos responderam.** O roteador pode filtrar ICMP. O acesso externo foi observado mesmo assim.
- **O gateway respondeu e os dois destinos externos falharam.** Confira a rota, a VPN e os filtros de saída. Esses resultados sozinhos não localizam uma falha na operadora.

Uma coluna do histórico representa uma rodada. Clique nela ou use as setas, Home e End no gráfico para consultar os resultados daquele horário. **Ver mais recente** volta a acompanhar o último resultado. O histórico recupera até 60 rodadas anteriores quando o diário está habilitado. O gateway de rodadas anteriores aparece sem o endereço local. A seleção volta à rodada mais recente quando sai dessa janela. **Limpar** apaga essas rodadas da tela e do diário com o monitor parado. **Copiar resumo** copia a rodada exibida com horário e alvos públicos, sem IPs locais, IP do gateway ou nome da interface.

A nova tela é independente do histórico de estabilidade do teste de velocidade. Seus resultados não alteram o cálculo de disponibilidade. Os destinos externos e o resolvedor recebem as tentativas de conexão e consultas enquanto a verificação estiver ativa. O aplicativo não modifica rotas, servidores DNS ou regras de firewall.

## Teste de velocidade em um clique

Abra **Teste de velocidade** e clique em **Iniciar teste**. A suíte abre em modo automático a cada sessão. O teste com até oito conexões paralelas pode usar até 2 GB de dados, além das verificações e do tráfego do protocolo.

A suíte consulta a lista regional e dá preferência à cidade estimada pelo IP. Se a cidade não aparecer, faz outra busca pelo nome sem acentos e consulta catálogos complementares quando necessário. A localização pode corresponder à saída da operadora. Um servidor de baixa latência do histórico recente também pode concorrer se o ID ainda estiver no catálogo.

A verificação usa a porta anunciada pelo serviço, com HTTPS e validação do certificado. A suíte verifica até seis candidatos em grupos de até três. Primeiro lê 1 KiB de cada candidato do grupo. Depois tenta confirmar um envio de 32 KiB, começando pela resposta mais rápida. As amostras ficam fora da medição e do histórico. Os bytes recebidos pela rede podem exceder a parte lida.

Se nenhum candidato confirmar as duas amostras, a suíte tenta o serviço de medição da Cloudflare em TCP 443. Os resultados dessa rota ficam em uma série separada. A suíte mede um único destino por rodada. Se a transferência completa falhar, preserva o último resultado válido. Com proxy HTTPS configurado, a suíte usa o método clássico pela rota do sistema, sem as sondagens diretas.

Em **Diagnóstico**, confira a cidade estimada, o número de servidores locais, a porta e as falhas observadas, quando disponíveis. Uma recusa de certificado indica que a identidade do servidor não pôde ser validada. Uma falha isolada não identifica bloqueio no roteador ou na operadora. A suíte não altera portas, regras de firewall nem certificados.

### Como repetir o teste no mesmo servidor

1. Clique em **Personalizar** e use **Fixar ID** para selecionar o servidor da última medição válida, quando disponível. Outra opção é **Comparar → Usar este servidor**. O botão seleciona o ID sem iniciar o teste.
2. Se preferir, use **Buscar servidores** e digite a cidade, o provedor ou o ID completo. Confira a empresa e a cidade. **Verificar HTTPS** faz apenas as duas verificações curtas em conexões diretas.
3. Clique em **Iniciar teste**. Um ID escolhido manualmente permanece fixo, mesmo em caso de falha. Clique em **Automático** para voltar à escolha em um clique.
4. Em caso de falha, o identificador na linha de erro corresponde à tentativa atual. Os mostradores marcados com **Último teste válido** ou **Histórico** podem pertencer a outro servidor. **Copiar diagnóstico** omite o IP, a estimativa da cidade, as URLs e o conteúdo das respostas.

## Como comparar com o Speedtest.net

1. Use o mesmo computador e a mesma interface. Pause sincronizações, downloads e outros testes. Mantenha a mesma configuração de VPN durante todas as rodadas.
2. No [Speedtest.net](https://www.speedtest.net/pt), anote o provedor do servidor, a cidade e, se disponível, o ID. Na suíte, clique em **Personalizar → Buscar servidores**, digite a cidade, o provedor ou o ID e selecione uma sugestão. A busca aceita nomes sem acento. O ID do resultado no site identifica uma medição e não serve para selecionar o servidor.
3. Alterne três testes em cada ferramenta, um por vez. Anote o horário, a interface, o servidor e os dois valores em Mbps. Para cada direção e ferramenta, ordene as três medidas e compare o valor central. Se os servidores forem diferentes, registre essa limitação.
4. Se uma etapa falhar, confira o ID e a causa em **Diagnóstico**. Repita no mesmo ID para manter a comparação.

Em **Personalizar**, a busca combina os catálogos disponíveis e dá preferência a endereços anunciados como HTTPS para o mesmo ID. A seleção manual usa o país estimado por IP quando disponível. A série da Cloudflare mede outra rota e não serve para comparação direta com um servidor do Speedtest.net.

### Métodos de medição

Em **Personalizar**, use o seletor ao lado de **Comparar** ou abra **Ajustes**. A escolha vale para a próxima medição. O texto acima dos mostradores identifica o método usado no resultado exibido.

Para investigar uma diferença de velocidade, mantenha o ID fixo. Faça uma medição em **Clássico** e, se a franquia permitir, outra em **Paralelo · 8**. Em **Detalhes** ou **Copiar medições**, confira o volume, a duração total da etapa e o pico de requisições simultâneas em relação ao limite. O pico conta requisições em andamento, inclusive as que aguardam uma resposta. No modo clássico, o tempo total inclui o preparo dos dados que o motor exclui da janela de cálculo da taxa. Uma rodada isolada serve para triagem. Repita a série separadamente em cada método para comparar medianas.

- **Clássico** usa o motor speedtest-cli. Se quiser comparar com a escolha automática do aplicativo, clique em **Fixar ID** depois de uma medição para usar esse servidor nas próximas rodadas.
- **HTTPS paralelo** permite 1, 4 ou 8 conexões com o mesmo servidor. Comece com quatro conexões em uma rede sem franquia. A janela para iniciar requisições dura até oito segundos por etapa. Cada etapa tem limites de 256 pedidos e 1 GB de dados de teste, além do tráfego do protocolo. As requisições em andamento podem terminar após a janela. O teste completo pode consumir cerca de 2 GB. Com proxy HTTPS configurado, use o clássico.
- O motor paralelo mantém conexões HTTPS, ajusta a carga de cada requisição e usa blocos de upload de 128 KB a 4 MB. Calcula a taxa em Mbps com o total de bytes das transferências completas multiplicado por oito, dividido pelo tempo real da fase e por um milhão. O tempo inclui o encerramento das transferências. Uma falha invalida a etapa. Servidores que não devolvem confirmação compatível podem exigir o modo clássico.
- Faça cada série sem trocar de interface, servidor, método ou número de conexões. A suíte separa as séries. Um teste executado no site e outro no aplicativo podem ter rotas e protocolos diferentes.

O modo clássico usa o [speedtest-cli 2.1.3](https://github.com/sivel/speedtest-cli#inconsistency). Os servidores disponíveis, o protocolo e o paralelismo podem diferir do teste no navegador. Nesse modo, a suíte segue o limite do motor, com no máximo 16 conexões por fase. O jitter exibido é a média das diferenças absolutas entre respostas ICMP consecutivas. O sinal “—” indica ausência de amostras suficientes. Não aplique fatores de correção para igualar medições.

### Análise de velocidade e relatório para o provedor

1. Abra **Teste de velocidade → Comparar**. Escolha o servidor e o método. Os resultados antigos sem método ficam em um grupo separado. O gráfico ordena as medições da mais antiga à mais recente, com espaço igual por teste. Alterne entre velocidade, jitter e perda ICMP. Um intervalo sem amostras aparece sem linha.
2. Clique em um ponto ou uma linha para comparar uma única medição. **Mediana de 3** usa as três últimas rodadas consecutivas da sessão no mesmo servidor, método e interface. Cada direção tem sua própria mediana. Resultados recuperados do disco ficam fora da série atual.
3. Em **Plano e Speedtest.net**, preencha a velocidade contratada de cada direção em Mbps. Para comparar com o site, digite um ou três pares de resultados. Confirme o ID do servidor ou, se ele não estiver disponível, a mesma empresa e cidade. Neste último caso, o relatório indica que o ID ficou sem confirmação. O percentual do plano equivale a 100 × medição / plano. A diferença para o site equivale a 100 × (medição − site) / site.
4. Em **Exportar**, selecione PDF, CSV ou TXT. A exportação inclui o grupo exibido, marca os testes comparados e usa hora local. O PDF traz o gráfico de velocidades. O CSV e o TXT também incluem os bytes e tempos de transferência quando disponíveis. A medição e a exportação são independentes. Nenhum relatório é enviado ao provedor automaticamente.

O app guarda o plano e o método escolhido nas preferências. Os dados digitados do site ficam na memória da sessão e nos arquivos que você exportar. A troca de interface ou IP local limpa essas referências. O histórico continua sujeito ao prazo da aba **Histórico e privacidade**. Desativar a gravação preserva o acesso à série atual em memória.

### Leitura dos mostradores

Durante a transferência, o arco mostra a taxa parcial acumulada. Ao final da etapa, o valor vem do cálculo do motor. A escala inicial de 1.000 Mbps aumenta se necessário. Os mostradores de jitter e perda usam as dez tentativas ICMP em repouso contra o servidor do teste. Abra **Detalhes** para ver o volume, a duração, o número de requisições e a latência em cada etapa.

A opção **Ajustes → Reutilizar conexões HTTPS no modo clássico** fica ativa inicialmente. Cada etapa tem seu próprio conjunto de conexões com o servidor escolhido. A reutilização depende do servidor. Com proxy HTTPS detectado ou com a opção desligada, a suíte mantém o transporte compatível. Para comparar os modos, copie a primeira série antes de trocar a opção e repita as três rodadas no mesmo servidor. O modo aparece junto ao resultado.

### Monitor de estabilidade

**Monitorar** inicia uma verificação independente do teste de velocidade. O monitor roda até você clicar em **Parar monitor** ou fechar o aplicativo, inclusive ao mudar de tela. O gráfico guarda os últimos 120 segundos em memória. Passe o ponteiro pelos pontos para inspecionar as amostras. A contagem de quedas vale para a sessão inteira do monitor.

- O monitor tenta um ping IPv4 para 1.1.1.1 a cada segundo. Se o ping falhar, tenta estabelecer uma conexão TCP com 8.8.8.8 na porta 443. Os tempos de espera podem alongar o intervalo. O monitor só faz essas consultas quando ativado.
- A linha mostra a latência ICMP em milissegundos. A cor amarela indica latência de pelo menos 100 ms ou jitter de pelo menos 15 ms. O jitter usa até cinco diferenças absolutas entre respostas consecutivas. A perda conta apenas as tentativas ICMP da janela de 120 segundos.
- Uma resposta ausente fica em amarelo na linha de zero. Três falhas consecutivas nos dois destinos indicam uma provável queda, marcada em vermelho abaixo da linha. Essa faixa é um indicador de estado, sem valor de latência. Bloqueios de rede podem causar o mesmo sinal. A indisponibilidade da ferramenta de ping interrompe o monitor.
- Altere os limites em **Ajustes** com o monitor e o teste parados. Os limites do monitor são independentes dos avisos do teste de velocidade.

### Histórico de estabilidade

Em **Teste de velocidade**, clique em **Monitorar**. Use **Histórico** para consultar sessões anteriores ou acompanhar a sessão atual. O histórico não inicia um teste de banda. A linha colorida resume a sessão toda. A tabela mostra o início, o fim observado, a duração e o desfecho de cada intervalo.

O aplicativo mede o período entre a primeira e a última amostra. Uma falha simultânea do ping e da conexão TCP abre uma sequência. Ao atingir o limite definido em **Ajustes**, a duração da queda provável passa a contar desde a primeira falha dessa sequência. Uma resposta de qualquer destino encerra a queda. Parar o monitor durante uma queda limita sua duração à última amostra e registra o fim da observação.

A disponibilidade estimada é a porcentagem do tempo observado sem queda provável. O cálculo exclui sequências sem confirmação e lacunas superiores a oito segundos entre amostras. Até existir um intervalo observado, a tela mostra “—”. Perda de ping com resposta TCP entra na contagem de perda ICMP e mantém o período disponível. Uma mudança de interface durante a sessão acompanha a conectividade do computador como um todo. Para comparar links, pare o monitor antes da troca e inicie outra sessão.

**Exportar** gera um relatório da sessão selecionada em PDF, CSV ou TXT. Os horários da tela são locais. Os arquivos usam UTC e identificam sessões parciais. Os destinos públicos podem limitar as respostas. Para investigar uma ocorrência, confira os horários com os registros do roteador e da operadora.

Por padrão, o monitor grava o resumo e os intervalos no arquivo local `database/stability.sqlite` do perfil da suíte. O registro contém horários, contagens, limite de confirmação e intervalos, sem IP do usuário, nome do computador ou SSID. Não há envio de relatórios nem exclusão automática. Gravações ocorrem nas transições, a cada 30 segundos de observação e ao encerrar. Após uma interrupção inesperada, o último registro salvo aparece como parcial.

Para usar o monitor sem manter novos registros em disco, desmarque **Ajustes → Salvar o histórico de estabilidade neste computador**. A sessão continua disponível para exportação até iniciar outra ou fechar o app. O ajuste preserva as sessões já salvas e o histórico separado de velocidade.

### Latência durante as transferências

A suíte mede o tempo de resposta ICMP do mesmo host em repouso, durante o download e durante o upload. Cada série sob carga começa na primeira requisição e termina com a transferência. A tabela em **Detalhes** mostra a mediana, a diferença em relação ao repouso e quantas respostas chegaram. Com menos de três respostas em uma etapa, a mediana fica indisponível. Uma transferência válida continua visível mesmo se o servidor limitar ICMP.

Um aumento de pelo menos 25 ms em uma etapa, jitter de pelo menos 15 ms em repouso ou perda parcial de respostas gera um aviso. São limites iniciais de triagem. O teste isolado não localiza a causa nem comprova congestionamento. O jitter e a perda no topo referem-se somente ao repouso.

A tela calcula a mediana dos três últimos testes válidos consecutivos no mesmo servidor, modo de transferência e interface. Trocar de interface ou IP local reinicia a série. O nome da interface reflete a rota IPv4 monitorada, que pode divergir da rota do teste em ambientes com VPN ou múltiplos links. Use **Copiar medições** para obter horários, ID do servidor, velocidades e latências. A cópia omite o endereço IP e o nome do provedor do usuário.

## Linux x86-64

A validação inclui Ubuntu 24.04 LTS, Debian 13 e Fedora 43. O pacote Linux é distribuído para testes pelo GitHub Actions. A partir da versão 1.11.0, a tela **Sobre** também reconhece o pacote Linux das futuras versões estáveis.

Após extrair o ZIP do Actions, abra o terminal na pasta do arquivo comprimido. Use uma sessão gráfica com as bibliotecas do Qt e XCB disponíveis.

```bash
tar -xzf NetworkDiagnosticSuite-Linux-x86_64.tar.gz
sha256sum -c SHA256SUMS
./NetworkDiagnosticSuite
```

A soma incluída serve para conferir a extração. Para verificar a procedência, baixe o pacote diretamente da execução do GitHub Actions deste repositório. Ping, Traceroute e RRT usam utilitários do sistema. No Ubuntu e Debian, os pacotes correspondentes são `iputils-ping` e `traceroute`. No Fedora, use `iputils` e `traceroute`. Para identificar a rota, prefira instalar `iproute2` no Ubuntu e Debian ou `iproute` no Fedora. Sem o comando `ip`, a suíte tenta localizar uma rota padrão da interface ativa em `/proc/net/route`. O painel de Wi-Fi lê o estado atual com `nmcli` sem solicitar nova varredura e requer o serviço NetworkManager ativo.

A versão 1.14.0 fixa as dependências diretas em `requirements.txt` e as principais ferramentas de empacotamento em `constraints.txt`. Os dois scripts conferem a compatibilidade das dependências com `pip check`. O teste `--verificar-loopback` exercita a criação e a restauração de um perfil temporário dentro do executável.

Para compilar em Linux com Python 3.11 e ambiente virtual ativo, use `python -m pip install -r requirements.txt pyinstaller` e depois `bash scripts/validar-linux.sh`.

## Privacidade e atualizações

- O histórico, os logs e as preferências ficam no perfil do usuário, em `NetworkDiagnosticSuite` dentro do diretório de dados do sistema. No Windows, normalmente fica em `%LOCALAPPDATA%\NetworkDiagnosticSuite`. A pasta de relatórios pode ser alterada nas configurações.
- O histórico de velocidade armazena data, servidor, métricas, método, volumes, duração e versão. A tabela adicional de latência preserva as medições da versão anterior. IP, coordenadas e provedor do usuário ficam fora do banco. Os arquivos locais não têm criptografia própria.
- O IP público começa oculto. Por padrão, o aplicativo consulta o ipify a cada 30 segundos e ao trocar de rede. Para impedir essas consultas, desmarque **Consultar o IP público no serviço ipify** e salve.
- A busca e a seleção automática consultam serviços de localização por IP (ipinfo.io ou ipwho.is) e os catálogos do Speedtest. Uma busca complementar pode enviar a cidade estimada ao Speedtest. Se os servidores regionais forem incompatíveis, a alternativa automática usa speed.cloudflare.com. O uso de um ID já selecionado dispensa nova consulta de localização. Os serviços acessados e os servidores de medição recebem o IP da conexão mesmo com o rodapé oculto.
- **Sobre → Verificar atualizações** consulta a versão estável do repositório público. A suíte aceita o executável de Windows x64 ou o arquivo compactado de Linux x86-64 conforme o sistema. Se faltar o pacote esperado, a tela avisa. Versões de homologação ficam fora da consulta.
- A consulta verifica as duas plataformas e compara o conteúdo de `SHA256SUMS` com os hashes da API antes de oferecer o download. A suíte limita a resposta da API a 1 MiB e o pacote a 300 MiB, usa HTTPS, confere nome, origem, tamanho, cabeçalho de formato e SHA-256. O atualizador também exige a assinatura Ed25519 do conjunto da versão. A v2.0.0 preserva a chave pública conferida na RC5. Só oferece arquivos cuja assinatura confere com essa chave. **Cancelar** interrompe a consulta ou o download e descarta o arquivo parcial assim que a leitura de rede retorna. Ao concluir, a tela mostra o caminho em Downloads. Feche a versão em uso antes de abrir o novo executável ou de iniciar o programa extraído no Linux. A instalação é manual.

## Verificar e compilar

Os testes usam diretório temporário, respostas simuladas de rede e a biblioteca de medição instalada. O comando de inicialização verifica as telas, o tema e o ícone sem iniciar os monitores de rede.

```powershell
.\.venv\Scripts\python.exe tests\verificar_suite.py .
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe main.py --verificar-inicio
```

Para testar o pacote no Windows, ative o ambiente virtual e execute o script de homologação.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -c constraints.txt pyinstaller
.\scripts\validar-windows.ps1
```

O script converte o PNG original em um ícone ICO com sete tamanhos usando o Qt. Ele usa o comando de empacotamento abaixo e verifica, no pacote, a abertura e o retorno de Equipamentos, Ping, Traceroute e de um serviço TCP temporário do painel NOC em 127.0.0.1. O argumento `--verificar-loopback` repete essa verificação.

```powershell
python -I scripts/icone_windows.py
pyinstaller --clean --noconfirm scripts/NetworkDiagnosticSuite.spec
python -I -X utf8 scripts/nativos.py dist/NetworkDiagnosticSuite.exe
```

O arquivo de configuração do PyInstaller mantém a distribuição em arquivo único sem console, os recursos, o ícone e o gancho do pyqtgraph. A lista de bibliotecas é obtida na análise e conferida uma segunda vez no executável concluído. O script Linux usa a mesma configuração.

O pacote Windows usa Python 3.14. O Qt usa o provedor TLS do Windows (Schannel), sem importar o segundo par de DLLs do OpenSSL encontrado no ambiente de compilação. O Python mantém suas próprias bibliotecas TLS. O teste de abertura confere o provedor no executável Windows. O ensaio do Qt com servidor local exige uma recusa explícita do certificado de teste. O Linux e o ensaio de transporte do perfil mantêm o Python 3.11.

### Chave de distribuição e avisos

Em **Sobre → Licenças e avisos**, selecione **Bibliotecas nativas**. Busque, por exemplo, `Qt6Core`. O nome ao lado do arquivo indica onde procurar o aviso. No Linux, os itens que começam por **Linux ·** trazem os textos disponíveis na máquina de compilação. A origem técnica não determina os termos de cada componente incorporado. Consulte o [procedimento de revisão](DISTRIBUICAO.md#revisar-as-bibliotecas).

Abra **Sobre → Licenças e avisos** para consultar o inventário e buscar um trecho na licença do componente selecionado. O pacote reúne os textos disponíveis nos metadados das dependências, as ferramentas de compilação, os textos GNU LGPLv3 e GPLv3 e a referência do Qt. O inventário é local. Os arquivos de compilação não substituem a revisão de bibliotecas nativas e dos termos de distribuição.

Use **Sobre → Copiar SHA-256** e compare os 64 caracteres da impressão digital da chave pública com o valor informado pelo responsável em canal independente. O hash da chave é diferente do hash do instalador. Somente o responsável pela distribuição precisa do [assistente de preparação](DISTRIBUICAO.md#preparar-a-chave-de-distribuição). O assistente fica fora do aplicativo e dos pacotes da versão estável.

### Ensaio de distribuição

O fluxo da Fase 24 compila os dois pacotes em ambiente de teste. O verificador confere a versão, o recurso do Windows, o cabeçalho das notas, a impressão digital de referência e o manifesto. A assinatura de produção é reservada aos arquivos da tag protegida.

- O pacote usa PySide6 Essentials e gráficos 2D. Os fluxos de compilação conferem as versões instaladas, a licença declarada e os avisos do PyPI de cada pacote listado em `requirements.txt` e `constraints.txt` aplicável à plataforma. Reproduza no ambiente limpo de compilação com `python -I -X utf8 scripts/auditar_dependencias.py --consultar`. A consulta envia nomes e versões ao PyPI. A opção sem consulta imprime o inventário local. Para cada versão estável, reveja também as bibliotecas nativas e os avisos de licença aplicáveis.
- Os fluxos de Windows e Linux executam `scripts/validar_atualizacao.py` com o caminho do pacote recém-compilado. O ensaio usa o código da tela Sobre, um servidor HTTPS no próprio computador, um certificado temporário e uma pasta descartável. Testa rejeição de manifesto alterado, cancelamento, repetição, SHA-256 e preservação de um arquivo anterior. A instalação continua manual.
- Para testar a volta à versão anterior em campo, guarde a versão conhecida e uma cópia do perfil criada nela, fora da pasta do executável. Use um perfil descartável no ensaio. Feche a suíte antes de trocar de versão. Se os dados mudaram, preserve a cópia mais recente antes de restaurar a cópia compatível com a anterior. Confira histórico, preferências e relatórios.

### Publicação de uma versão estável

O comando `python -I scripts/release.py v2.0.0` confere a versão do aplicativo e o recurso do Windows. Com `--stable`, o comando exige uma compilação estável e uma chave pública de distribuição. A presença de um marcador de candidata impede a publicação.

O [guia de distribuição](DISTRIBUICAO.md) orienta a primeira instalação verificada, a assinatura local e o retorno. A tag de origem prepara os dois pacotes. A publicação exige uma segunda ação sobre a mesma tag, a execução validada e uma assinatura externa. Veja também as [notas da versão](RELEASE_NOTES.md) e os [critérios de homologação](ROADMAP.md).
