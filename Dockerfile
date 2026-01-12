# 使用官方 Python 3.11 slim 版本（基於 Debian，較小巧）
FROM python:3.11-slim

# 設定工作目錄
WORKDIR /app

# 先安裝系統層級依賴（spacy 需要一些編譯工具和語言模型相關套件）
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 升級 pip 並安裝 Python 依賴
COPY requirements.txt .
RUN pip install --no-cache-dir -U pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt

# 安裝 spacy 中文/英文模型（根據你實際需求選擇）
# 這裡同時安裝 en_core_web_sm（你程式碼中使用的模型）
RUN python -m spacy download en_core_web_sm

# 複製專案檔案
COPY . .

# 暴露 FastAPI 預設埠
EXPOSE 8000

# 容器啟動時執行指令（使用 uvicorn 運行）
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]