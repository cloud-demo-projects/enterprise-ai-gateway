FROM ghcr.io/berriai/litellm:1.113.7

WORKDIR /app
COPY src/ /app/src/
COPY config/litellm/config.yaml /app/config.yaml
