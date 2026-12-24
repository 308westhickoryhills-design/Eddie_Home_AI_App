FROM python:3.13-slim
WORKDIR /opt
COPY requirements.txt .
RUN pip install --no-cache-dir --no-deps -r requirements.txt
COPY *.py *.html *.js ./eddie/
ENV PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/health',timeout=3)"
CMD ["python","-m","eddie.server"]
