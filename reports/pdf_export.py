from datetime import datetime
from html import escape

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPdfWriter, QTextDocument


def export_to_pdf(filepath: str, title: str, headers: list, data: list) -> None:
    """Renderiza a tabela como HTML e converte nativamente para PDF via Qt."""
    html = f"""
    <html>
    <head>
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; }}
            h2 {{ text-align: center; color: #333333; }}
            p {{ text-align: center; color: #666666; font-size: 12px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 20px; font-size: 11px; }}
            th, td {{ border: 1px solid #AAAAAA; padding: 6px; text-align: center; }}
            th {{ background-color: #0078D4; color: white; font-weight: bold; }}
            tr:nth-child(even) {{ background-color: #F9F9F9; }}
        </style>
    </head>
    <body>
        <h2>Relatório de Diagnóstico - {escape(title)}</h2>
        <p>Data e Hora de Geração: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>
        <table>
            <thead>
                <tr>
                    {"".join(f"<th>{escape(h)}</th>" for h in headers)}
                </tr>
            </thead>
            <tbody>
    """

    for row in data:
        html += "<tr>"
        for col in row:
            html += f"<td>{escape(str(col))}</td>"
        html += "</tr>"

    html += """
            </tbody>
        </table>
    </body>
    </html>
    """

    document = QTextDocument()
    document.setHtml(html)

    pdf_writer = QPdfWriter(filepath)
    pdf_writer.setPageMargins(QMarginsF(10, 10, 10, 10))
    document.print_(pdf_writer)
