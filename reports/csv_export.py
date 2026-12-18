import csv


def export_to_csv(filepath: str, headers: list, data: list) -> None:
    """Gera um arquivo CSV compatível nativamente com Microsoft Excel (UTF-8-SIG)."""
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(headers)
        for row in data:
            writer.writerow(
                [
                    "'" + value
                    if isinstance(value, str)
                    and value.lstrip().startswith(("=", "+", "-", "@"))
                    and len(value) > 1
                    else value
                    for value in row
                ]
            )
