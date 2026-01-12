# 1. 建置映像（記得最後面有個點 . 代表當前目錄）
docker build -t article-tag-analyzer .

# 2. 執行容器（最常用方式）
docker run -d \
  --name tag-analyzer \
  -p 8000:8000 \
  -v $(pwd)/dictionary.db:/app/dictionary.db \
  article-tag-analyzer

# 或者開發時想要熱重載（適合 debug）
docker run -it --rm \
  -p 8000:8000 \
  -v $(pwd):/app \
  article-tag-analyzer \
  uvicorn main:app --host 0.0.0.0 --port 8000 --reload