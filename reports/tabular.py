import csv
import io
from html import escape
from pathlib import Path

from PySide6.QtCore import QIODevice, QMarginsF, QSaveFile
from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument


def render(output, sections, method):
    pdf = QPdfWriter(output)
    pdf.setPageSize(QPageSize(QPageSize.A4))
    pdf.setResolution(96)
    pdf.setPageMargins(QMarginsF(13, 13, 13, 13))
    doc = QTextDocument()
    doc.setDefaultStyleSheet(
        "body {font: 10pt 'Segoe UI',sans-serif;color:#203345} h2 {color:#075772} th {color:white;background:#174465} td {background:#edf3f7}"
    )
    body = ["<body><b>Network Diagnostic Suite</b>"]
    for title, headers, rows in sections:
        body.append(f"<h2>{title}</h2><table width='100%' cellpadding='4'><thead><tr>")
        body.extend(f"<th>{name}</th>" for name in headers)
        body.append("</tr></thead>")
        for row in rows:
            body.append("<tr>" + "".join("<td>" + escape(v) + "</td>" for v in row) + "</tr>")
        body.append("</table>")
    doc.setHtml("".join(body) + f"<p>{method}</p></body>")
    doc.print_(pdf)


def export_tables(path, sections, method):
    suffix = Path(path).suffix.lower()
    if suffix not in (".pdf", ".txt", ".csv"):
        raise ValueError("Escolha um arquivo PDF, CSV ou TXT.")
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError
    try:
        if suffix == ".pdf":
            render(output, sections, method)
        else:
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=";" if suffix == ".csv" else "\t")
            for title, headers, rows in sections:
                writer.writerow([title])
                writer.writerow(headers)
                for row in rows:
                    writer.writerow(
                        ["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in row]
                    )
                writer.writerow([])
            writer.writerow([method])
            data = buf.getvalue().encode("utf-8-sig")
            if output.write(data) != len(data):
                raise OSError
    except Exception:
        output.cancelWriting()
        output.commit()
        raise
    if not output.commit():
        raise OSError
