# LUMIN AI Agent — container image
# Builds the Node.js server (server.js) plus the Python agent (agent.py).
# Run with docker-compose.yml, which also provides the Ollama service.
# The server binds 127.0.0.1 by default inside the container; the compose
# file maps port 3000 to the host. LAN-wide access inside the container
# network still requires the token in .lumin_token (see SECURITY.md).

FROM node:20-bookworm-slim

# Python + media tooling the agent needs (ffmpeg for audio, portaudio for mic)
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-pip python3-venv \
      ffmpeg portaudio19-dev curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Node dependencies first (better layer caching)
COPY package.json package-lock.json ./
RUN npm ci --omit=dev

# Python dependencies
COPY requirements.txt ./
RUN python3 -m pip install --no-cache-dir --break-system-packages -r requirements.txt

# Application code
COPY . .

# Runtime directories the compose volumes expect
RUN mkdir -p /app/tts_cache /app/memory_data /app/uploads

ENV NODE_ENV=production
ENV PORT=3000
ENV OLLAMA_HOST=http://ollama:11434

EXPOSE 3000

CMD ["node", "server.js"]
