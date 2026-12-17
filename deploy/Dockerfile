# Relay container recipe (contract 11.4). Plain pip, no uv.
# The relay needs the git binary and the openssl binary (JWT signing), and a persistent disk
# mounted at /data for the server clone and the on-disk queue.
FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git openssl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml LICENSE README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

# The private key and the client secret are mounted as files at run time, never copied here.
RUN useradd --system --create-home relay && mkdir -p /data && chown relay /data
USER relay
VOLUME ["/data"]
EXPOSE 8080

# The module name below is set by the relay lane; change it here if the entry point differs.
CMD ["python", "-m", "sunreeview.relay"]
