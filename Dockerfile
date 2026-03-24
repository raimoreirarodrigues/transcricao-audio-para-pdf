FROM python:3.10-slim

WORKDIR /app

# Instala ffmpeg e libs de áudio
RUN apt-get update && apt-get install -y \
    ffmpeg \
    build-essential \
    libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# No Dockerfile, antes do COPY . .
RUN apt-get update && apt-get install -y fonts-dejavu-core

# Cria as pastas necessárias e dá permissão
RUN mkdir -p uploads outputs && chmod 777 uploads outputs

EXPOSE 8000

# Comando robusto para rodar a API
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]