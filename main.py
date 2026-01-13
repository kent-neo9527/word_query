from pydantic import BaseModel
import aiosqlite
from typing import Dict, List
from collections import Counter
import spacy
import nltk
from nltk.stem import WordNetLemmatizer
from nltk.corpus import wordnet
from fastapi import FastAPI, Query, HTTPException
# 建議提前執行一次（只需執行一次）
# python -m spacy download en_core_web_sm
# 以及確保已下載 nltk 資料：
# nltk.download('wordnet')
# nltk.download('omw-1.4')

nlp = spacy.load("en_core_web_sm", disable=["parser", "ner"])
lemmatizer = WordNetLemmatizer()

app = FastAPI(
    title="文章詞性標籤分布統計 API",
    description="分析文章中出現的詞彙，按 tag 分類統計，並返回文章中出現過的完整詞典記錄",
    version="0.3.0"
)

DATABASE_PATH = "dictionary.db"
TABLE_NAME = "words"


class ArticleInput(BaseModel):
    text: str
    min_word_length: int = 3  # 過濾過短的詞


class TagStatResult(BaseModel):
    total_valid_words: int  # 有 tag 的有效詞總出現次數
    tag_distribution: Dict[str, float]  # tag → 占比 (0~1)
    tag_counts: Dict[str, int]  # tag → 總出現次數
    content_words_by_tag: Dict[str, List[dict]]  # tag → 文章中出現過的完整記錄（含 count_in_article）
    unknown_words_count: int  # 無 tag / 查不到的詞總出現次數


async def process_article(text: str, min_word_len: int = 2) -> TagStatResult:
    # ── 1. 分詞 + 詞形還原 + 過濾 ───────────────────────────────
    doc = nlp(text.lower())

    valid_pos = {"NOUN", "VERB", "ADJ", "ADV", "PROPN"}

    words = []
    for token in doc:
        if (
                token.is_alpha and
                not token.is_stop and
                len(token.text) >= min_word_len and
                token.pos_ in valid_pos
        ):
            pos_char = token.pos_[0].lower()
            lemma = lemmatizer.lemmatize(
                token.text,
                pos=pos_char if pos_char in 'nvar' else 'n'
            )
            if len(lemma) >= min_word_len:
                words.append(lemma)

    if not words:
        return TagStatResult(
            total_valid_words=0,
            tag_distribution={},
            tag_counts={},
            content_words_by_tag={},
            unknown_words_count=0
        )

    # ── 2. 詞頻統計 ─────────────────────────────────────────────
    word_counter = Counter(words)

    # ── 3. 批量查詢所有出現詞的完整記錄 ─────────────────────────
    unique_words = list(word_counter.keys())
    placeholders = ','.join(['?'] * len(unique_words))

    query = f"""
        SELECT * FROM {TABLE_NAME}
        WHERE word IN ({placeholders})
    """

    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, unique_words) as cursor:
            rows = await cursor.fetchall()

    word_to_record = {dict(row)['word']: dict(row) for row in rows}

    # ── 4. 按 tag 分組 + 收集完整記錄 ───────────────────────────
    tag_to_records = {}
    unknown_count = 0

    for word, count in word_counter.items():
        record = word_to_record.get(word)
        if not record:
            unknown_count += count
            continue

        tag = record.get('tag', '').strip()
        if not tag:
            unknown_count += count
            continue

        if tag not in tag_to_records:
            tag_to_records[tag] = []

        record_copy = dict(record)  # 避免修改原始資料
        record_copy["count_in_article"] = count
        tag_to_records[tag].append(record_copy)

    # ── 5. 排序：每個 tag 內按文章出現次數降序 ──────────────────
    content_words_by_tag = {
        tag: sorted(
            records,
            key=lambda x: x["count_in_article"],
            reverse=True
        )
        for tag, records in tag_to_records.items()
    }

    # ── 6. 統計總數與占比 ───────────────────────────────────────
    tag_counter = Counter()
    for records in tag_to_records.values():
        for r in records:
            tag_counter[r['tag']] += r['count_in_article']

    total_valid = sum(tag_counter.values())

    if total_valid == 0:
        return TagStatResult(
            total_valid_words=0,
            tag_distribution={},
            tag_counts={},
            content_words_by_tag={},
            unknown_words_count=unknown_count
        )

    distribution = {
        tag: round(count / total_valid, 4)
        for tag, count in tag_counter.most_common()
    }

    return TagStatResult(
        total_valid_words=total_valid,
        tag_distribution=distribution,
        tag_counts=dict(tag_counter),
        content_words_by_tag=content_words_by_tag,
        unknown_words_count=unknown_count
    )


@app.post("/api/article/tag-stats", response_model=TagStatResult)
async def analyze_article_tags(input_data: ArticleInput):
    """
    提交一篇文章，得到：
    • 各 tag 的出現次數與占比
    • 文章中實際出現過且有 tag 的單詞完整資料庫記錄（按出現次數排序）
    """
    try:
        result = await process_article(input_data.text, input_data.min_word_length)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"處理失敗：{str(e)}")


def get_synonyms_antonyms(word: str, pos: str = None, max_synonyms: int = 12) -> Dict[str, List[str]]:
    """
    使用 WordNet 獲取近義詞與反義詞

    參數:
        word: 要查詢的單詞
        pos: 詞性過濾，可選值: 'n'(noun), 'v'(verb), 'a'(adj), 'r'(adv), 's'(satellite adj)
        max_synonyms: 最多返回多少個近義詞（避免結果過多）

    """
    synonyms = set()
    antonyms = set()

    # 取得所有可能的 synset
    synsets = wordnet.synsets(word, pos=pos)

    if not synsets:
        return {"synonyms": [], "antonyms": [], "found": False}

    for synset in synsets:
        # 收集近義詞 (lemmas)
        for lemma in synset.lemmas():
            # 替換底線為空格，呈現更自然
            name = lemma.name().replace('_', ' ')
            if name.lower() != word.lower():  # 排除自己
                synonyms.add(name)

            # 收集反義詞
            for ant in lemma.antonyms():
                ant_name = ant.name().replace('_', ' ')
                antonyms.add(ant_name)

    # 排序並限制數量
    sorted_synonyms = sorted(list(synonyms))[:max_synonyms]
    sorted_antonyms = sorted(list(antonyms))

    return {
        "synonyms": sorted_synonyms,
        "antonyms": sorted_antonyms,
        "found": bool(sorted_synonyms or sorted_antonyms),
        "synset_count": len(synsets),
        "note": "結果來自 WordNet，可能不包含所有現代用法或俚語"
    }


@app.get("/api/word/relations", response_model=Dict)
async def get_word_relations(
        word: str = Query(..., min_length=1, description="要查詢的英文單詞"),
        pos: str = Query(
            None,
            description="可選詞性過濾: n(名詞), v(動詞), a(形容詞), r(副詞)",
            regex="^[nvarsa]?$"
        ),
        max_synonyms: int = Query(12, ge=3, le=35, description="最多返回近義詞數量")
):
    """
    查詢單詞的近義詞與反義詞 (WordNet)

    示例：
    • GET /api/word/relations?word=beautiful
    • GET /api/word/relations?word=run&pos=v
    • GET /api/word/relations?word=big&max_synonyms=8
    """
    word = word.strip().lower()

    if not word:
        raise HTTPException(status_code=400, detail="請提供有效單詞")

    result = get_synonyms_antonyms(word, pos=pos, max_synonyms=max_synonyms)

    if not result["found"]:
        raise HTTPException(
            status_code=404,
            detail=f"WordNet 中找不到 '{word}' 的近/反義關係 (可能不存在或無對應詞性)"
        )

    return {
        "word": word,
        **result
    }


# 簡單健康檢查
@app.get("/health")
async def health():
    try:
        # 測試 WordNet 是否可用
        wordnet.synsets("test")
        return {"status": "healthy", "wordnet": "loaded"}
    except Exception:
        return {"status": "error", "wordnet": "not loaded"}

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",  # 假設檔案名為 main.py，可自行修改
        host="0.0.0.0",
        port=8000,
        reload=True  # 開發環境建議開啟
    )