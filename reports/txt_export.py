from datetime import datetime

def export_to_txt(filepath: str, title: str, headers: list, data: list) -> None:
    """Gera um arquivo TXT com colunas dinamicamente alinhadas."""
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f"=== Relatório de Diagnóstico: {title} ===\n")
        f.write(f"Gerado em: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("-" * 80 + "\n\n")

        col_widths = [len(h) for h in headers]
        for row in data:
            for i, col in enumerate(row):
                if len(str(col)) > col_widths[i]:
                    col_widths[i] = len(str(col))

        header_line = " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers))
        f.write(header_line + "\n")
        f.write("-" * len(header_line) + "\n")

        for row in data:
            row_line = " | ".join(str(c).ljust(col_widths[i]) for i, c in enumerate(row))
            f.write(row_line + "\n")