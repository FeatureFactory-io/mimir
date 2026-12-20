FROM python:3.14-slim
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN apt-get update && apt-get install -y --no-install-recommends git graphviz jq ripgrep postgresql-client && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 engineer
COPY requirements.txt requirements-facade.txt /tmp/deps/
RUN pip install --no-cache-dir -r /tmp/deps/requirements.txt -r /tmp/deps/requirements-facade.txt pytest-cov pytest-html && python -m playwright install --with-deps chromium
COPY vendor-templates /tmp/vendor-templates
COPY bpe09_browser_assets.py /tmp/
RUN python /tmp/bpe09_browser_assets.py && rm -rf /tmp/vendor-templates
