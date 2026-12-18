# Network Diagnostic Suite

Aplicativo de diagnóstico de redes para Windows e Linux x86-64, desenvolvido por Igor Coutinho em Python e PySide6. A versão 1.5.0 está em homologação. As [versões publicadas](https://github.com/igorcoutinho1/Network-Diagnostic-Suite/releases) ficam em um repositório separado.

## Antes de testar

Se você usa um clone antigo, guarde uma cópia particular do histórico, das preferências e dos relatórios antes de trocar de branch. Esta versão cria um perfil separado e não importa dados antigos automaticamente. A alternativa mais simples é descompactar o código da versão de teste em uma pasta nova.

O executável pode ser aberto sem instalar Python. Para executar o código-fonte no PowerShell, use Python 3.11 e abra a pasta que contém `main.py`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Diagnósticos

- **Visão geral** acompanha o tráfego recebido e enviado pela interface da rota IPv4 ativa. Os gráficos cobrem os últimos 60 segundos. O volume inclui os demais programas abertos na máquina.
- **Ping, Traceroute, DNS e MTR** mostram respostas, tempos e perdas. Uma ausência de resposta intermediária pode ocorrer mesmo quando o destino final responde.
- **Teste de velocidade** mede as transferências em Mbps e mostra o servidor, a latência ICMP, o jitter e a perda. O teste pode consumir muitos dados.
- **Wi-Fi** mostra a conexão ativa informada pelo NetworkManager no Linux ou pelo serviço WLAN no Windows. Confira a permissão de localização do sistema se o Windows restringir a consulta.
- **Portas TCP e Caminho TCP** destinam-se a redes onde você tem autorização para fazer diagnósticos. Caminho TCP está disponível apenas no Windows e pode exigir privilégios adicionais. Um tempo esgotado isolado não determina a causa.
- As telas com **Exportar** oferecem TXT, CSV e PDF. Confira os dados da rede antes de compartilhar um arquivo.

## Como comparar com o Speedtest.net

1. Use o mesmo computador e a mesma interface. Pause sincronizações, downloads e outros testes. Mantenha a mesma configuração de VPN durante todas as rodadas.
2. No [Speedtest.net](https://www.speedtest.net/pt), anote o provedor do servidor, a cidade e, se disponível, o ID. Na suíte, clique em **Buscar servidores**, digite a cidade, o provedor ou o ID e selecione uma sugestão.
3. Alterne três testes em cada ferramenta, um por vez. Anote o horário, a interface, o servidor e os dois valores em Mbps. Para cada direção e ferramenta, ordene as três medidas e compare o valor central. Se os servidores forem diferentes, registre essa limitação.
4. Se uma etapa falhar, tente outro servidor HTTPS. Um teste parcial não entra no histórico. A tela identifica o resultado anterior quando ele existir na sessão.

A lista é filtrada pelo país estimado a partir do IP. Na seleção automática, o aplicativo compara até cinco servidores próximos usando a mediana de pelo menos duas respostas entre três tentativas. Se nenhum atingir esse mínimo, usa o mais próximo da localização estimada. A localização da saída da operadora pode diferir da cidade do usuário.

O motor é o [speedtest-cli 2.1.3](https://github.com/sivel/speedtest-cli#inconsistency). Os servidores disponíveis, o protocolo e o paralelismo podem diferir do teste no navegador. A suíte usa a quantidade de conexões indicada pelo motor, limitada a 16 por fase. O jitter exibido é a média das diferenças absolutas entre respostas ICMP consecutivas. O sinal “—” indica ausência de amostras suficientes. Não aplique fatores de correção para igualar medições.

### Latência durante as transferências

A suíte mede o tempo de resposta ICMP do mesmo host em repouso, durante o download e durante o upload. Cada série sob carga começa na primeira requisição e termina com a transferência. A tabela mostra a mediana, a diferença em relação ao repouso e quantas respostas chegaram. Com menos de três respostas em uma etapa, a mediana fica indisponível. Uma transferência válida continua visível mesmo se o servidor limitar ICMP.

Um aumento de pelo menos 25 ms em uma etapa, jitter de pelo menos 15 ms em repouso ou perda parcial de respostas gera um aviso. São limites iniciais de triagem. O teste isolado não localiza a causa nem comprova congestionamento. O jitter e a perda no topo referem-se somente ao repouso.

A tela calcula a mediana dos três últimos testes válidos consecutivos no mesmo servidor e interface. Trocar de interface ou IP local reinicia a série. O nome da interface reflete a rota IPv4 monitorada, que pode divergir da rota do teste em ambientes com VPN ou múltiplos links. Use **Copiar medições** para obter horários, ID do servidor, velocidades e latências. A cópia omite o endereço IP e o nome do provedor do usuário.

## Linux x86-64

A validação inclui Ubuntu 24.04 LTS, Debian 13 e Fedora 43. O pacote Linux é distribuído para testes pelo GitHub Actions. O download de atualizações dentro da suíte continua exclusivo do Windows.

Após extrair o ZIP do Actions, abra o terminal na pasta do arquivo comprimido. Use uma sessão gráfica com as bibliotecas do Qt e XCB disponíveis.

```bash
tar -xzf NetworkDiagnosticSuite-Linux-x86_64.tar.gz
sha256sum -c SHA256SUMS
./NetworkDiagnosticSuite
```

A soma incluída serve para conferir a extração. Para verificar a procedência, baixe o pacote diretamente da execução do GitHub Actions deste repositório. Ping, Traceroute e MTR usam utilitários do sistema. No Ubuntu e Debian, os pacotes correspondentes são `iputils-ping` e `traceroute`. No Fedora, use `iputils` e `traceroute`. O painel de Wi-Fi lê o estado atual com `nmcli` sem solicitar nova varredura e requer o serviço NetworkManager ativo.

Para compilar em Linux com Python 3.11 e ambiente virtual ativo, use `python -m pip install -r requirements.txt pyinstaller` e depois `bash scripts/validar-linux.sh`.

## Privacidade e atualizações

- O histórico, os logs e as preferências ficam no perfil do usuário, em `NetworkDiagnosticSuite` dentro do diretório de dados do sistema. No Windows, normalmente fica em `%LOCALAPPDATA%\NetworkDiagnosticSuite`. A pasta de relatórios pode ser alterada nas configurações.
- O histórico novo armazena data, servidor, métricas e versão. A tabela adicional de latência preserva as medições da versão anterior. IP, coordenadas e provedor do usuário ficam fora do banco. Os arquivos locais não têm criptografia própria.
- O IP público começa oculto. Por padrão, o aplicativo consulta o ipify a cada 30 segundos e ao trocar de rede. Para impedir essas consultas, desmarque **Consultar o IP público no serviço ipify** e salve.
- Buscar servidores ou iniciar o teste de velocidade faz consultas externas de localização aproximada por IP (ipinfo.io ou ipwho.is) e ao serviço de medição. Esses serviços recebem o IP da conexão mesmo com o rodapé oculto.
- A opção **Sobre → Verificar atualizações** consulta a publicação estável no GitHub. O download exige o nome esperado, a origem permitida, o tamanho e o SHA-256 informados na publicação. A verificação usa os metadados da mesma origem e não substitui uma assinatura independente. O aplicativo não inicia o executável recebido.

## Verificar e compilar

Os testes usam diretório temporário, respostas simuladas de rede e a biblioteca de medição instalada. O comando de inicialização verifica as telas, o tema e o ícone sem iniciar os monitores de rede.

```powershell
.\.venv\Scripts\python.exe tests\verificar_suite.py .
.\.venv\Scripts\python.exe main.py --verificar-inicio
```

Para testar o pacote no Windows, ative o ambiente virtual e execute o script de homologação.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install pyinstaller Pillow
.\scripts\validar-windows.ps1
```

O script usa o comando de empacotamento abaixo e verifica, no pacote, a abertura e o retorno de Ping e Traceroute em 127.0.0.1. O argumento `--verificar-loopback` repete essa verificação.

```powershell
pyinstaller --noconfirm --onefile --windowed --icon="assets/icons/app_icon.png" --add-data "assets;assets" --name "NetworkDiagnosticSuite" main.py
```

A versão exibida na janela, na abertura e em Sobre vem de `APP_VERSION` em `constants.py`. Antes de uma publicação, confira também `version.txt` e a tag. O fluxo de publicação existente é reservado às tags `v*`.

Consulte os [critérios de homologação](ROADMAP.md) antes de promover uma versão.
