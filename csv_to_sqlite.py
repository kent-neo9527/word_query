import sqlite3
import csv
from tqdm import tqdm
import os

# 配置
CSV_FILE = f"D:\py_code\ECDICT\stardict.csv"     # ← 修改成你的 csv 路径
DB_FILE = "dictionary.db"
TABLE_NAME = "words"
CHUNK_SIZE = 50000

def create_table(conn):
    cursor = conn.cursor()
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
        word        TEXT NOT NULL,
        tag         TEXT NOT NULL,
        phonetic    TEXT,
        definition  TEXT,
        translation TEXT,
        pos         TEXT,
        collins     TEXT,
        oxford      TEXT,
        bnc         INTEGER,
        frq         INTEGER,
        exchange    TEXT,
        detail      TEXT,
        audio       TEXT,
        PRIMARY KEY (word, tag)
    )
    """)
    conn.commit()


def import_csv_to_normalized_tags():
    if not os.path.exists(CSV_FILE):
        print(f"找不到 CSV 文件：{CSV_FILE}")
        return

    conn = sqlite3.connect(DB_FILE)
    create_table(conn)
    cursor = conn.cursor()

    total_rows = 0
    inserted_pairs = 0
    skipped = 0

    with open(CSV_FILE, 'r', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)

        chunk = []

        for row in tqdm(reader, desc="处理中", unit="行"):
            total_rows += 1

            word = row.get('word', '').strip()
            if not word:
                continue

            tags_str = row.get('tag', '').strip()
            if not tags_str:
                # 如果原本就没有 tag，也可以选择插入一条 tag 为空的记录
                # 这里我们跳过（根据你的需求也可以改成插入空 tag）
                continue

            # 拆分 tags
            tags = [t.strip() for t in tags_str.split() if t.strip()]

            # 准备其他字段（统一处理空值）
            other_fields = (
                row.get('phonetic', ''),
                row.get('definition', ''),
                row.get('translation', ''),
                row.get('pos', ''),
                row.get('collins', ''),
                row.get('oxford', ''),
                int(row.get('bnc', 0)) if row.get('bnc', '').isdigit() else 0,
                int(row.get('frq', 0)) if row.get('frq', '').isdigit() else 0,
                row.get('exchange', ''),
                row.get('detail', ''),
                row.get('audio', '')
            )

            for tag in tags:
                # 准备完整插入数据
                data = (word, tag) + other_fields
                chunk.append(data)

                if len(chunk) >= CHUNK_SIZE:
                    try:
                        cursor.executemany("""
                            INSERT OR IGNORE INTO words
                            (word, tag, phonetic, definition, translation, pos,
                             collins, oxford, bnc, frq, exchange, detail, audio)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, chunk)
                        inserted_pairs += len(chunk)
                        conn.commit()
                        chunk = []
                    except Exception as e:
                        print(f"批量插入出错: {e}")
                        conn.rollback()
                        chunk = []  # 清空，避免无限循环

        # 最后一批
        if chunk:
            try:
                cursor.executemany("""
                    INSERT OR IGNORE INTO words
                    (word, tag, phonetic, definition, translation, pos,
                     collins, oxford, bnc, frq, exchange, detail, audio)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, chunk)
                inserted_pairs += len(chunk)
                conn.commit()
            except Exception as e:
                print(f"最后一批插入失败: {e}")
                conn.rollback()

    conn.close()

    print("\n转换完成！")
    print(f"原始 CSV 行数: {total_rows:,}")
    print(f"成功插入 (word,tag) 组合数: {inserted_pairs:,}")
    print(f"跳过/重复的组合数: {skipped:,}")
    print(f"数据库文件: {os.path.abspath(DB_FILE)}")


if __name__ == "__main__":
    import_csv_to_normalized_tags()