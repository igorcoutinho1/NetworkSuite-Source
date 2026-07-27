# workers/port_scanner_worker.py
import socket
from PySide6.QtCore import QThread, Signal

# Dicionário de Inteligência de Serviços (Mapeamento)
SERVICE_MAP = {
    # --- BANCOS DE DADOS ---
    1433: "SQL Server",
    3306: "MySQL / MariaDB",
    5432: "PostgreSQL",
    1521: "Oracle DB",
    27017: "MongoDB",
    6379: "Redis",
    
    # --- INFRAESTRUTURA E ACESSO REMOTO ---
    22: "SSH",
    21: "FTP",
    23: "Telnet",
    3389: "RDP (Acesso Remoto)",
    5900: "VNC",
    
    # --- ARQUIVOS E REDE LOCAL ---
    445: "SMB (Compartilhamento Windows)",
    139: "NetBIOS",
    389: "LDAP / Active Directory",
    53: "DNS",
    
    # --- WEB E APLICAÇÕES ---
    80: "HTTP",
    443: "HTTPS",
    8080: "HTTP Alternativo / Proxy"
}

class PortScannerWorker(QThread):
    progress = Signal(int, int)        # current_port, total_ports
    result = Signal(int, str, str)     # port, status, service_name (Nossa nova coluna!)
    finished = Signal()

    def __init__(self, ip: str, ports_text: str):
        super().__init__()
        self.ip = ip
        self.ports_text = ports_text
        self._is_running = True

    def run(self):
        ports_to_scan = self._parse_ports(self.ports_text)
        total = len(ports_to_scan)

        for i, port in enumerate(ports_to_scan):
            if not self._is_running:
                break
            
            # 1. Faz a checagem real na rede
            status = self._check_port(self.ip, port)
            
            # 2. Consulta o nosso dicionário inteligente
            # Se a porta não estiver no dicionário, ele escreve "Desconhecido"
            service_name = SERVICE_MAP.get(port, "Desconhecido")
            
            # 3. Envia os 3 dados para a interface atualizar a tabela
            self.result.emit(port, status, service_name)
            self.progress.emit(i + 1, total)
            
        self.finished.emit()

    def stop(self):
        self._is_running = False

    def _parse_ports(self, text: str) -> list:
        ports = []
        parts = text.split(',')
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # Suporte para ranges (ex: 80-90)
            if '-' in part:
                try:
                    start, end = part.split('-')
                    ports.extend(range(int(start.strip()), int(end.strip()) + 1))
                except ValueError:
                    pass
            else:
                # Suporte para porta única
                try:
                    ports.append(int(part))
                except ValueError:
                    pass
                    
        # Remove duplicatas e coloca em ordem crescente
        return sorted(list(set(ports)))

    def _check_port(self, ip: str, port: int) -> str:
        # Cria um socket TCP padrão
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.5) # Meio segundo é suficiente para testes locais/rápidos
        
        try:
            # Tenta conectar. Retorna 0 se houver sucesso (porta aberta)
            result = sock.connect_ex((ip, port))
            if result == 0:
                return "Aberta"
            else:
                return "Filtrada / Bloqueada"
        except Exception:
            return "Erro ao testar"
        finally:
            sock.close()