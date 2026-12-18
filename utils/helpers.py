from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QMenu, QMessageBox, QPushButton, QTableWidget, QWidget

from config import ConfigManager
from reports.csv_export import export_to_csv
from reports.pdf_export import export_to_pdf
from reports.txt_export import export_to_txt


def extract_table_data(table: QTableWidget) -> tuple[list, list]:
    """Extrai cabeçalhos e linhas do QTableWidget."""
    headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
    data = []
    for r in range(table.rowCount()):
        row_data = [
            table.item(r, c).text() if table.item(r, c) else "" for c in range(table.columnCount())
        ]
        data.append(row_data)
    return headers, data


def get_export_path(module_name: str, ext: str) -> Path:

    date_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
    filename = f"{module_name}_{date_str}.{ext}"
    return Path(ConfigManager().get("export_path")) / filename


def setup_export_menu(
    button: QPushButton, table: QTableWidget, module_name: str, parent: QWidget
) -> None:
    """Anexa um QMenu interativo ao botão de exportação."""
    menu = QMenu(parent)

    def handle_export(ext: str):
        if table.rowCount() == 0:
            QMessageBox.warning(parent, "Aviso", "A tabela está vazia. Realize um teste primeiro.")
            return

        try:
            headers, data = extract_table_data(table)
            filepath = get_export_path(module_name, ext)
            filepath.parent.mkdir(parents=True, exist_ok=True)

            if ext == "txt":
                export_to_txt(str(filepath), module_name, headers, data)
            elif ext == "csv":
                export_to_csv(str(filepath), headers, data)
            elif ext == "pdf":
                export_to_pdf(str(filepath), module_name, headers, data)

            QMessageBox.information(
                parent, "Sucesso", f"Relatório exportado com sucesso em:\n{filepath}"
            )
        except Exception as e:
            QMessageBox.critical(parent, "Erro", f"Erro ao exportar relatório:\n{e}")

    menu.addAction("Texto (.txt)", lambda: handle_export("txt"))
    menu.addAction("Planilha (.csv)", lambda: handle_export("csv"))
    menu.addAction("Documento (.pdf)", lambda: handle_export("pdf"))

    button.setMenu(menu)
    button.setEnabled(True)
