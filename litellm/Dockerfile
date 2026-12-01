FROM ghcr.io/berriai/litellm:main-latest

WORKDIR /app
COPY litellm/config.yaml /app/config.yaml

EXPOSE 4000

# The official LiteLLM image uses the litellm executable as its entrypoint.
CMD ["--config", "/app/config.yaml", "--host", "0.0.0.0", "--port", "4000", "--num_workers", "1"]
