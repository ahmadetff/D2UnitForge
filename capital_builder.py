import os
import json
from config import OUTPUT_CAPITALS_HTML
from parsers import parse_capitals_data


def build_capitals_html():
    print("Собираем интерактивные столицы...")
    capitals = parse_capitals_data()
    json_str = json.dumps(capitals, ensure_ascii=False).replace('</', '<\\/')

    tpl_path = os.path.join(os.path.dirname(__file__), "capital_template.html")
    with open(tpl_path, "r", encoding="utf-8") as f:
        template = f.read()

    final_html = template.replace("PUZZLE_DATA_PLACEHOLDER", json_str)
    with open(OUTPUT_CAPITALS_HTML, "w", encoding="utf-8") as f:
        f.write(final_html)
    print(f"  Готово! Столицы сохранены в {OUTPUT_CAPITALS_HTML}")


if __name__ == "__main__":
    build_capitals_html()