# Homologação da versão 1.4.0

## Verificações automatizadas

Execute `python tests/verificar_suite.py .` na raiz do projeto. A opção `--json` gera os resultados por critério. O conjunto cobre os 44 critérios da auditoria anterior e 12 verificações complementares, incluindo integridade do download, privacidade, troca de interface, escolha de servidor e CSV.

A simulação usa amostras conhecidas para conferir unidades, cálculos, falhas e estados visuais. Ela não mede o link do computador nem confirma a disponibilidade externa do catálogo de servidores.

## Validação no Windows

- [ ] Abrir o EXE sem console, em uma pasta nova e sem instalação do Python. Conferir ícone, versão, leitura das 11 telas e escala de tela a 100% e 125%.
- [ ] Alternar entre cabo e Wi-Fi. Conferir o nome da interface, o IP local e a reinicialização do gráfico. Desativar a consulta de IP público e reabrir o aplicativo.
- [ ] Conferir Ping, Traceroute, DNS, MTR, Wi-Fi e os diagnósticos TCP em ambiente autorizado. Cancelar uma tarefa ativa, repetir e fechar a janela durante uma consulta.
- [ ] Realizar a [comparação com o Speedtest.net](README.md#como-comparar-com-o-speedtestnet) e registrar também CPU, VPN, servidor e horário. Se o servidor não constar em ambos os catálogos, documentar a diferença. Validar cancelamento, perda de conectividade e nova tentativa.
- [ ] Exportar os relatórios, conferir acentos e nomes de arquivos, reabrir a suíte e confirmar as configurações e a persistência do histórico.
- [ ] Testar a atualização com uma publicação controlada antes de distribuir a versão. Verificar a confirmação manual e a remoção de arquivos parciais.

## Próximas entregas

1. Comparar o motor de velocidade com uma alternativa mantida e compatível com distribuição. Medir latência em repouso e sob carga para diagnosticar lentidão durante chamadas, downloads e uploads.
2. Validar assinatura do executável, dependências do fluxo de publicação e política de retenção do histórico local.
3. Isolar comandos e permissões específicos do Windows. Preparar pacotes e ensaios independentes para Ubuntu LTS, Debian e Fedora. O suporte Linux completo ainda está pendente.
4. Avaliar um assistente opcional depois da estabilização. Priorizar a explicação das medições e orientações revisadas para o sistema detectado. Manter o usuário no controle de cada ação.
