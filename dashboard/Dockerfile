FROM python:3.12-slim

# Don't write .pyc files; print logs straight away (so CloudWatch gets them).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Packages first: this layer is reused as long as requirements.txt doesn't change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY .streamlit/ .streamlit/

# Run as a normal user, not root.
RUN useradd --create-home appuser
USER appuser

EXPOSE 8501

# API_BASE_URL comes from an environment variable at run time (the load balancer URL on AWS).
# headless: no email question and no browser in a container.
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]