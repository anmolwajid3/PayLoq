# Ollama model server for the Liquidity Lab API (private Fly app, no public address).
FROM ollama/ollama:latest

# Listen on all interfaces inside Fly's private network.
ENV OLLAMA_HOST=0.0.0.0:11434
# Keep a loaded model in memory for 30 minutes between chat answers.
ENV OLLAMA_KEEP_ALIVE=30m

EXPOSE 11434
