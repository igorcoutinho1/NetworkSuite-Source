# Homologação da versão 1.5.0

## Validação reproduzível

- Execute `python tests/verificar_suite.py .` para os 56 critérios de regressão. A opção `--json` gera resultados por critério.
- Execute `python -m unittest discover -s tests -p "test_*.py"` para verificar medições sob carga, privacidade, compatibilidade do histórico, ferramentas nativas e mudança de interface.
- A simulação usa dados conhecidos para verificar cálculos e falhas. A velocidade da conexão e a disponibilidade externa dos servidores exigem medições em campo.
- Os fluxos de homologação em branches `fase-*` compilam e abrem o pacote no Windows e no Linux. A verificação de loopback usa Ping e Traceroute com 127.0.0.1. A matriz Linux verifica o mesmo arquivo em contêineres do Ubuntu 24.04, Debian 13 e Fedora 43.

## Validação em campo

- [ ] Abrir o aplicativo em uma pasta nova, conferir o ícone, a versão, o redimensionamento e o acesso a cada tela em 100% e 125% de escala.
- [ ] Alternar entre cabo e Wi-Fi, validar o nome da interface e a reinicialização dos gráficos e das séries. Desabilitar o IP público e reabrir o aplicativo.
- [ ] Consultar Ping, Traceroute, DNS, MTR e Wi-Fi em ambiente autorizado. Conferir as permissões de localização no Windows e o NetworkManager no Linux. Testar Caminho TCP apenas no Windows.
- [ ] Realizar a [comparação com o Speedtest.net](README.md#como-comparar-com-o-speedtestnet) e registrar CPU, VPN, servidor e horário. Comparar as medianas de três rodadas, uma por vez. Usar o botão de cópia para registrar as amostras de latência.
- [ ] Repetir a medição com ICMP indisponível e conferir a ausência de valores artificiais. Cancelar durante download e upload e verificar se o último resultado válido permanece visível.
- [ ] Conferir os relatórios, o histórico e a persistência das configurações após reiniciar.
- [ ] Validar a atualização manual no Windows com uma publicação controlada antes de distribuir uma versão estável.

## Próximas entregas

1. Avaliar um segundo motor de velocidade, conforme as medições em campo e as condições de distribuição.
2. Revisar assinatura de pacotes, dependências e retenção do histórico. Preparar a distribuição estável e o atualizador para Linux.
3. Avaliar orientações assistidas após a estabilização e limitar as recomendações ao sistema operacional detectado.
