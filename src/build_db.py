"""data/labels.json으로 data/labels.db(SQLite)를 만든다. labels.json을 고친 뒤 다시 실행하면 된다."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
COLUMNS = [
    "code", "category", "name", "instruction", "mark_text", "shape",
    "max_temp", "strength", "detergent", "prohibited", "image",
]


def build() -> int:
    data = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
    with closing(sqlite3.connect(DATA / "labels.db")) as db, db:
        db.executescript("""
            DROP TABLE IF EXISTS labels;
            DROP TABLE IF EXISTS categories;
            DROP TABLE IF EXISTS source;
            CREATE TABLE source (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE categories (id TEXT PRIMARY KEY, name TEXT NOT NULL, sort INTEGER NOT NULL);
            CREATE TABLE labels (
                code        TEXT PRIMARY KEY,                       -- KS K 0021 기호 번호
                category    TEXT NOT NULL REFERENCES categories(id),
                name        TEXT NOT NULL,
                instruction TEXT NOT NULL,                          -- 세탁법 문장
                mark_text   TEXT NOT NULL,                          -- 기호 안에 적힌 글자 (줄 구분: /)
                shape       TEXT NOT NULL,                          -- 기호 모양
                max_temp    INTEGER,                                -- 최대 온도(℃)
                strength    TEXT,                                   -- 일반 / 약 / 매우 약
                detergent   TEXT,
                prohibited  INTEGER NOT NULL,                       -- 1이면 금지 기호
                image       TEXT NOT NULL
            );
        """)
        db.executemany("INSERT INTO source VALUES (?, ?)", data["source"].items())
        db.executemany(
            "INSERT INTO categories VALUES (?, ?, ?)",
            [(key, name, i) for i, (key, name) in enumerate(data["categories"].items(), 1)],
        )
        db.executemany(
            f"INSERT INTO labels VALUES ({', '.join('?' * len(COLUMNS))})",
            [[label[column] for column in COLUMNS] for label in data["labels"]],
        )
    return len(data["labels"])


if __name__ == "__main__":
    print(f"labels.db에 라벨 {build()}개를 저장했습니다.")
