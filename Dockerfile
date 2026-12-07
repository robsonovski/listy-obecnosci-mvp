FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-pol poppler-utils fonts-dejavu-core fonts-dejavu-extra libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# panel publiczny: spreparowany plik 15 MB może się rozpakować do kilku GB i zabić kontener
ENV OPENCV_IO_MAX_IMAGE_PIXELS=60000000 TZ=Europe/Warsaw
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# katalogi na wolumeny: listy i importy przeżywają przebudowę obrazu
RUN mkdir -p dane/szkolenia wyniki && useradd -m panel && chown -R panel /app
USER panel
EXPOSE 8501
# w kontenerze nasłuch na wszystkich interfejsach; dostęp z zewnątrz tylko przez Caddy
CMD ["streamlit", "run", "app.py", "--server.address", "0.0.0.0", "--server.port", "8501", "--server.headless", "true"]
