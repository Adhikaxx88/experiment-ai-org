FROM python:3.13-slim
RUN python -m pip install --no-cache-dir openpyxl==3.1.5 pdfplumber==0.11.9 python-docx==1.2.0
ENV PYTHONDONTWRITEBYTECODE=1
