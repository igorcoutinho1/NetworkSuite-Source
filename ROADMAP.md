# 🗺️ Roadmap de Desenvolvimento - Network Diagnostic Suite v1.1.0

## 1. Scanner de Portas Inteligente (Smart Port Scanner)
**Objetivo:** Identificar serviços específicos (Bancos de Dados, Infraestrutura) e automatizar testes locais.
*   [ ] **Auto-Localhost:** Se o campo de IP for deixado em branco, o sistema testará nativamente a própria máquina (`127.0.0.1` ou o IP Local atual).
*   [ ] **Reconhecimento de Serviços:** Adicionar um dicionário no Worker para traduzir portas em serviços reais (Ex: `1433` = `SQL Server`, `3389` = `RDP`).
*   [ ] **Perfis de Varredura (Presets na UI):** Adicionar botões rápidos na tela:
    *   `Bancos de Dados` (1433, 3306, 5432, 1521, 27017)
    *   `Infraestrutura / Acesso Remoto` (22, 21, 3389, 445, 139)
    *   `Web / Padrão` (80, 443, 8080)

## 2. Analisador de Rota TCP (Telnet Trace / TCP Path)
**Objetivo:** Descobrir em qual exato roteador/firewall da rede uma porta está sendo bloqueada.
*   [ ] **Nova UI (`ui/tcp_path_window.py`):** Tela com campos para `IP Alvo` e `Porta Alvo`, contendo uma tabela de saltos (Hops).
*   [ ] **Novo Worker (`workers/tcp_path_worker.py`):** Lógica que envia pacotes TCP (flag SYN) incrementando o TTL (Time To Live).
*   [ ] **Aviso de Privilégio:** Como a manipulação de pacotes TCP puros (Raw Sockets) requer elevação de administrador no Windows, adicionar verificação de privilégios e alerta na tela.