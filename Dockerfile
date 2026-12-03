FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Kolkata DATA_DIR=/app/data
WORKDIR /app

COPY requirements-live.txt .
RUN pip install --no-cache-dir -r requirements-live.txt

COPY live ./live
COPY .streamlit ./.streamlit
EXPOSE 8502

HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8502/_stcore/health')" || exit 1
CMD ["streamlit", "run", "live/app.py", "--server.address=0.0.0.0", "--server.port=8502", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
